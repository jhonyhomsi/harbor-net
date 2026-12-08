from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException

from app.db import DB_PATH, query
from app.drivers.resolver import LiveProbingDisabled, live_enabled
from app.services.poller import POLL_SECONDS, POLLER_DISABLED
from app.services.sync import sync_inventory
from app.routers.setup import live_off_blocked, load_inventory_or_block
from app.models import Device, DeviceDetail, Overview, OverviewGroup, Port, Site, Vlan, ActivityItem

router = APIRouter(prefix="/api", tags=["network"])

# key MUST equal the devices.group_name value it counts (the singular naming the
# device table and the add-device form both use). Keeping a separate plural key
# here is what made the console, the form and the stored rows disagree.
GROUPS = [
    ("firewall", "Firewalls", "device", "firewall"),
    ("switch", "Switches", "device", "switch"),
    ("ap", "Access points", "device", "ap"),
    ("server", "Servers", "device", "server"),
    ("cctv", "CCTV", "device", "cctv"),
    ("laptop_group", "Lab laptops", "device", "laptop_group"),
    ("site", "Remote sites", "site", "remote"),
]


def _label(rows: list, now: str) -> list:
    """Every row was produced by a real probe; say so and keep its error."""
    for r in rows:
        r["source"] = "live"
        r["polled_at"] = r.get("last_reply") or now
        r["probe_error"] = r.get("probe_error")
    return rows


def _count(sql: str) -> int:
    return query(sql)[0]["n"]


def _summary(up: int, degraded: int, down: int) -> str:
    if down:
        return f"{down} down"
    if degraded:
        return f"{degraded} degraded"
    return f"{up} up"


def _count_group(kind: str, key: str) -> tuple[int, int, int, int]:
    if kind == "device":
        rows = query(
            "SELECT CASE WHEN status = 'down' AND COALESCE(scheduled_off, 0) = 1 "
            "THEN 'scheduled_off' ELSE status END AS status, COUNT(*) AS n "
            "FROM devices WHERE group_name = ? GROUP BY 1",
            (key,),
        )
    else:
        rows = query(
            "SELECT CASE WHEN vpn_status = 'up' THEN 'up' "
            "WHEN vpn_status = 'degraded' THEN 'degraded' ELSE 'down' END AS status, "
            "COUNT(*) AS n FROM sites WHERE kind = ? GROUP BY 1",
            (key,),
        )
    counts = {"up": 0, "degraded": 0, "down": 0}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + r["n"]
    total = sum(counts.values())
    return total, counts["up"], counts["degraded"], counts["down"]


@router.get("/overview", response_model=Overview)
def overview():
    groups = []
    for key, label, kind, match in GROUPS:
        total, up, degraded, down = _count_group(kind, match)
        groups.append(OverviewGroup(
            key=key, label=label, total=total, up=up, degraded=degraded, down=down,
            summary=_summary(up, degraded, down),
        ))
    last = query("SELECT MAX(last_reply) AS m FROM devices")
    polled_at = (last[0]["m"] if last and last[0]["m"] else None) or datetime.now(timezone.utc).isoformat()
    down_count = query("SELECT COUNT(*) AS n FROM devices WHERE status = 'down' AND COALESCE(scheduled_off, 0) = 0")[0]["n"]
    scheduled_off_count = query("SELECT COUNT(*) AS n FROM devices WHERE status = 'down' AND scheduled_off = 1")[0]["n"]
    degraded_count = query("SELECT COUNT(*) AS n FROM devices WHERE status = 'degraded'")[0]["n"]
    waiting = query("SELECT COUNT(*) AS n FROM approvals WHERE status = 'waiting'")[0]["n"]
    active = query("SELECT COUNT(*) AS n FROM vouchers WHERE status = 'active'")[0]["n"]
    return Overview(
        polled_at=polled_at,
        down_count=down_count,
        scheduled_off_count=scheduled_off_count,
        degraded_count=degraded_count,
        waiting_approvals=waiting,
        active_vouchers=active,
        source="live" if live_enabled() else "off",
        device_count=_count("SELECT COUNT(*) AS n FROM devices"),
        groups=groups,
    )


@router.get("/devices", response_model=list[Device])
def list_devices(group: Optional[str] = None, status: Optional[str] = None, site: Optional[str] = None):
    sql = "SELECT d.* FROM devices d"
    where, params = [], []
    if site is not None:
        sql += " LEFT JOIN sites s ON s.id = d.site_id"
        where.append("(s.name = ? OR CAST(d.site_id AS TEXT) = ?)")
        params += [site, site]
    if group:
        where.append("d.group_name = ?")
        params.append(group)
    if status:
        where.append("d.status = ?")
        params.append(status)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY d.id"
    return _label(query(sql, params), datetime.now(timezone.utc).isoformat())


@router.get("/devices/{name}", response_model=DeviceDetail)
def get_device(name: str):
    rows = query("SELECT * FROM devices WHERE name = ?", (name,))
    if not rows:
        raise HTTPException(status_code=404, detail="device not found")
    dev = rows[0]
    ports = query(
        "SELECT * FROM ports WHERE "
        "(device_name = ? AND port_number = ?) OR device_name = ? "
        "ORDER BY device_name, port_number",
        (dev["uplink_device"], dev["uplink_port"], name),
    ) if dev["uplink_device"] is not None else query(
        "SELECT * FROM ports WHERE device_name = ? ORDER BY port_number", (name,)
    )
    dev["ports"] = ports
    _label([dev], datetime.now(timezone.utc).isoformat())
    return dev


@router.get("/vlans", response_model=list[Vlan])
def list_vlans():
    return query("SELECT * FROM vlans ORDER BY vlan_id")


@router.get("/sites", response_model=list[Site])
def list_sites():
    return query("SELECT * FROM sites ORDER BY id")


@router.get("/activity", response_model=list[ActivityItem])
def list_activity(limit: int = 50):
    return query("SELECT * FROM activity ORDER BY happened_at DESC LIMIT ?", (limit,))


@router.get("/ports", response_model=list[Port])
def list_ports(device: Optional[str] = None):
    if device:
        return query("SELECT * FROM ports WHERE device_name = ? ORDER BY port_number", (device,))
    return query("SELECT * FROM ports ORDER BY device_name, port_number")


@router.post("/poll")
def poll():
    """Probe every inventory device now. Read-only towards the network."""
    if not live_enabled():
        raise live_off_blocked()
    load_inventory_or_block()
    try:
        result = sync_inventory()
    except LiveProbingDisabled:
        raise live_off_blocked() from None
    result["recovered"] = [
        r["name"]
        for r in result["results"]
        if r["previous_status"] is not None
        and r["previous_status"] != "up"
        and r["status"] == "up"
    ]
    return result


@router.get("/status")
def status():
    return {
        "service": "harbor-net-console",
        "poll_seconds": POLL_SECONDS,
        "poller_disabled": POLLER_DISABLED,
        "db_path": str(DB_PATH),
        "counts": {
            "devices": _count("SELECT COUNT(*) AS n FROM devices"),
            "approvals_waiting": _count("SELECT COUNT(*) AS n FROM approvals WHERE status = 'waiting'"),
            "vouchers_active": _count("SELECT COUNT(*) AS n FROM vouchers WHERE status = 'active'"),
            "messages": _count("SELECT COUNT(*) AS n FROM messages"),
        },
    }
