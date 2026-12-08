"""Real, read-only agent tools: ping sweep and switch port status.

Nothing here writes to a device. Results come only from real probes of
inventory devices; a failed probe is reported with its real error text and
nothing is ever substituted.
"""
from __future__ import annotations

import asyncio
import json
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Optional

from fastapi import HTTPException

from app.db import execute
from app.drivers import get_driver
from app.drivers.base import utc_now_iso
from app.drivers.icmp import IcmpDriver
from app.drivers.resolver import driver_kwargs, live_enabled, safe_load_inventory
from app.errors import SETUP_REQUIRED, action_blocked

SETUP_HINT = (
    "Add a device in Device setup (or in backend/config/inventory.local.yml) "
    "and start the server with HARBOR_LIVE=1."
)

# read-only OIDs used by the port status read
OID_IF_NAME = "1.3.6.1.2.1.31.1.1.1.1"
OID_IF_DESCR = "1.3.6.1.2.1.2.2.1.2"
OID_IF_ADMIN = "1.3.6.1.2.1.2.2.1.7"
OID_IF_OPER = "1.3.6.1.2.1.2.2.1.8"
OID_IF_LAST_CHANGE = "1.3.6.1.2.1.2.2.1.9"
OID_PETH_DETECT = "1.3.6.1.2.1.105.1.1.1.6"

IF_STATUS = {1: "up", 2: "down", 3: "testing", 4: "unknown", 5: "dormant",
             6: "notPresent", 7: "lowerLayerDown"}
PETH_STATUS = {1: "disabled", 2: "searching", 3: "deliveringPower", 4: "fault",
               5: "test", 6: "otherFault"}

PORT_DRIVERS = ("snmp", "ssh")
SSH_PORT_COMMAND = "show interfaces status"


def _now() -> str:
    return utc_now_iso()


def store_tool_result(tool_name: str, payload: dict) -> int:
    """Same storage as the original tools: one tool_results row, no message."""
    return execute(
        "INSERT INTO tool_results (message_id, tool_name, ran_at, payload_json) "
        "VALUES (?, ?, ?, ?)",
        (None, tool_name, _now(), json.dumps(payload)),
    )


def required_env_names(entry: Any) -> list[str]:
    """Env var NAMES the entry's driver will read (refs, else driver defaults)."""
    names = set((entry.refs or {}).values())
    kw = driver_kwargs(entry)
    if entry.driver == "snmp":
        names.add(kw.get("community_env", "HARBOR_SNMP_COMMUNITY"))
    elif entry.driver == "ssh":
        names.add(kw.get("username_env", "HARBOR_SSH_USER"))
        names.add(kw.get("password_env", "HARBOR_SSH_PASS"))
    return sorted(n for n in names if n)


def missing_env_names(entry: Any) -> list[str]:
    return [n for n in required_env_names(entry) if not os.environ.get(n)]


def inventory_state() -> tuple[Any, Optional[str]]:
    """(inventory or None, error text or None). Zero devices -> None."""
    inv, err = safe_load_inventory()
    if inv is not None and not inv.devices:
        return None, "the inventory has no devices"
    return inv, err


def probing_missing() -> list[str]:
    """What is missing before any probe can run. Empty list = ready."""
    missing: list[str] = []
    if not live_enabled():
        missing.append("HARBOR_LIVE is not set to 1")
    inv, _err = inventory_state()
    if inv is None:
        missing.append("no devices in the inventory")
    return missing


# ---------------------------------------------------------------- ping sweep
def _ping_entry(entry: Any) -> dict[str, Any]:
    try:
        probe = IcmpDriver(entry.host, timeout=entry.timeout).probe()
        reachable, latency, error = probe.reachable, probe.latency_ms, probe.error
        polled = probe.polled_at
    except Exception as exc:  # report the real failure
        reachable, latency, polled = False, None, _now()
        error = "%s: %s" % (type(exc).__name__, exc)
    return {
        "name": entry.name,
        "ip": entry.host,
        "driver": entry.driver,
        "group": entry.group,
        "site": entry.site,
        "reachable": bool(reachable),
        "latency_ms": latency,
        "result": "reply" if reachable else "no reply",
        "error": None if reachable else (error or "no reply"),
        "polled_at": polled,
    }


def ping_sweep(group: Optional[str] = None, site: Optional[str] = None) -> dict[str, Any]:
    """ICMP-ping every inventory device host. Raises a 409 prompt if not set up."""
    missing = probing_missing()
    if missing:
        raise action_blocked(
            SETUP_REQUIRED,
            "ping_sweep",
            "Ping sweep needs live probing turned on and at least one device in the inventory.",
            SETUP_HINT,
            missing=missing,
        )
    inv, _err = inventory_state()
    entries = [
        e for e in inv.devices
        if (group is None or e.group == group) and (site is None or e.site == site)
    ]
    if not entries:
        raise action_blocked(
            SETUP_REQUIRED,
            "ping_sweep",
            "No inventory device matches the requested filter.",
            "Add a device with that group or site in Device setup, or remove the filter.",
            missing=["no inventory device with group=%r site=%r" % (group, site)],
        )
    with ThreadPoolExecutor(max_workers=min(16, len(entries))) as pool:
        details = list(pool.map(_ping_entry, entries))
    replied = sum(1 for d in details if d["reachable"])
    ran_at = _now()
    payload = {
        "targets": len(details),
        "replied": replied,
        "no_reply": len(details) - replied,
        "details": details,
        "filter": {"group": group, "site": site},
        "source": "live",
        "polled_at": ran_at,
    }
    tid = store_tool_result("ping_sweep", payload)
    return {"id": tid, "tool_name": "ping_sweep", "source": "live",
            "ran_at": ran_at, "payload": payload}


# ------------------------------------------------------- switch port status
class PortReadError(Exception):
    """The device is set up but the read-only port read failed."""


def build_driver(entry: Any) -> Any:
    """Construct the inventory entry's real read-only driver."""
    cls = get_driver(entry.driver)
    return cls(entry.host, timeout=entry.timeout, **driver_kwargs(entry))


def _snmp_walk_via_driver(drv: Any, oid: str) -> dict[str, str]:
    """Read-only GETNEXT walk of one allowlisted column, using the driver's
    own host/port/community/timeout and its OID allowlist check."""
    from app.drivers.snmp import _check_oid

    _check_oid(oid)
    community = drv._community()
    if not community:
        return {"error": "no community string in env %s" % drv._community_env}

    async def run() -> dict[str, Any]:
        from pysnmp.hlapi.v3arch.asyncio import (
            CommunityData, ContextData, ObjectIdentity, ObjectType,
            SnmpEngine, UdpTransportTarget, walk_cmd,
        )
        engine = SnmpEngine()
        try:
            target = UdpTransportTarget.create(
                (drv.host, drv.port), timeout=drv.timeout, retries=0
            )
            if asyncio.iscoroutine(target):
                target = await target
            values: dict[str, str] = {}
            async for err_ind, err_stat, err_idx, var_binds in walk_cmd(
                engine,
                CommunityData(community, mpModel=1 if drv.version == "2c" else 0),
                target,
                ContextData(),
                ObjectType(ObjectIdentity(oid)),
                lexicographicMode=False,
            ):
                if err_ind:
                    return {"error": str(err_ind)}
                if err_stat:
                    return {"error": "%s at %s" % (err_stat.prettyPrint(), err_idx)}
                for name, val in var_binds:
                    values[str(name)] = str(val)
            return {"values": values}
        finally:
            closer = getattr(engine, "close_dispatcher", None)
            if callable(closer):
                try:
                    closer()
                except Exception:
                    pass

    try:
        return asyncio.run(run())
    except Exception as exc:
        return {"error": "%s: %s" % (type(exc).__name__, exc)}


def _walk(drv: Any, oid: str) -> dict[int, str]:
    """{ifIndex: value} for one column. Raises PortReadError on failure."""
    walker = getattr(drv, "walk", None)
    res = walker(oid) if callable(walker) else _snmp_walk_via_driver(drv, oid)
    if "error" in res:
        raise PortReadError(res["error"])
    out: dict[int, str] = {}
    for full, val in (res.get("values") or {}).items():
        full = str(full)
        if not full.startswith(oid + "."):
            continue
        idx = full[len(oid) + 1:]
        try:
            out[int(idx.split(".")[-1]) if "." in idx else int(idx)] = val
        except ValueError:
            continue
    return out


def _status(val: Any) -> Optional[str]:
    try:
        return IF_STATUS.get(int(val), str(val))
    except (TypeError, ValueError):
        return str(val) if val is not None else None


def _snmp_ports(drv: Any) -> dict[str, Any]:
    names = {}
    name_error = None
    try:
        names = _walk(drv, OID_IF_NAME)
    except PortReadError as exc:
        name_error = str(exc)
    if not names:
        try:
            names = _walk(drv, OID_IF_DESCR)
        except PortReadError as exc:
            raise PortReadError(name_error or str(exc)) from None
    if not names:
        raise PortReadError(name_error or "device returned no interfaces")
    admin = _walk(drv, OID_IF_ADMIN)
    oper = _walk(drv, OID_IF_OPER)
    try:
        last = _walk(drv, OID_IF_LAST_CHANGE)
    except PortReadError:
        last = {}
    poe_note = None
    try:
        poe = _walk(drv, OID_PETH_DETECT)
    except PortReadError as exc:  # no PoE table is normal; never fail the call
        poe, poe_note = {}, str(exc)
    ports = []
    for idx in sorted(names):
        poe_val = poe.get(idx)
        try:
            poe_txt = PETH_STATUS.get(int(poe_val), str(poe_val)) if poe_val is not None else None
        except ValueError:
            poe_txt = str(poe_val)
        ports.append({
            "index": idx,
            "name": names[idx],
            "admin": _status(admin.get(idx)),
            "link": _status(oper.get(idx)),
            "last_change": last.get(idx),
            "poe": poe_txt,
        })
    out: dict[str, Any] = {"ports": ports, "transport": "snmp"}
    if poe_note and not poe:
        out["poe_note"] = "no PoE table read: %s" % poe_note
    return out


def _ssh_ports(drv: Any) -> dict[str, Any]:
    res = drv.run_show(SSH_PORT_COMMAND)  # validated by the driver allowlist
    if "error" in res:
        raise PortReadError(res["error"])
    raw = [ln for ln in (res.get("output") or "").splitlines() if ln.strip()]
    ports = []
    header = raw[0].lower().split() if raw else []
    if header[:1] == ["port"] and "status" in header:
        for ln in raw[1:]:
            parts = ln.split()
            if not parts or parts[0].lower() == "port":
                continue
            state = next((p for p in parts[1:] if p.lower() in (
                "connected", "notconnect", "disabled", "err-disabled", "inactive")), None)
            if state is None:
                continue
            ports.append({
                "name": parts[0],
                "admin": "down" if state.lower() == "disabled" else "up",
                "link": "up" if state.lower() == "connected" else "down",
                "state": state,
                "last_change": None,
                "poe": None,
            })
    return {"ports": ports, "raw": raw, "command": res.get("command"), "transport": "ssh"}


def _port_matches(port: dict, wanted: str) -> bool:
    w = str(wanted).strip().lower()
    return w in (str(port.get("name", "")).lower(), str(port.get("index", "")).lower())


def switch_port_status(device: str, port: Optional[str] = None) -> dict[str, Any]:
    """Read port state from an inventory switch. Read-only (GET/WALK or show)."""
    feature = "switch_port_status"
    message = "Switch port status needs a switch in the inventory that is reachable over SNMP or SSH."
    missing: list[str] = []
    if not live_enabled():
        missing.append("HARBOR_LIVE is not set to 1")
    inv, err = inventory_state()
    entry = inv.by_name(device) if inv is not None else None
    if entry is None:
        missing.append("device %s is not in the inventory" % device)
    else:
        if entry.driver not in PORT_DRIVERS:
            missing.append("driver must be snmp or ssh (device %s uses %s, which cannot read ports)"
                           % (device, entry.driver))
        else:
            missing += ["env var %s is not set" % n for n in missing_env_names(entry)]
    if missing:
        raise action_blocked(
            SETUP_REQUIRED, feature, message,
            "In Device setup give %s driver snmp or ssh with its credential env var names "
            "under refs, export those variables and start the server with HARBOR_LIVE=1." % device,
            missing=missing, device=device,
        )
    try:
        drv = build_driver(entry)
        result = _snmp_ports(drv) if entry.driver == "snmp" else _ssh_ports(drv)
    except PortReadError as exc:
        raise HTTPException(status_code=502, detail="%s (%s via %s): %s"
                            % (device, entry.host, entry.driver, exc)) from None
    except Exception as exc:
        raise HTTPException(status_code=502, detail="%s (%s via %s): %s: %s"
                            % (device, entry.host, entry.driver, type(exc).__name__, exc)) from None
    ports = result["ports"]
    if port is not None:
        ports = [p for p in ports if _port_matches(p, port)]
    ran_at = _now()
    payload: dict[str, Any] = {
        "device": device,
        "host": entry.host,
        "driver": entry.driver,
        "port": port,
        "ports": ports,
        "source": "live",
        "polled_at": ran_at,
    }
    for key in ("raw", "command", "poe_note"):
        if key in result:
            payload[key] = result[key]
    tid = store_tool_result("switch.port_status", payload)
    return {"id": tid, "tool_name": "switch.port_status", "source": "live",
            "ran_at": ran_at, "payload": payload}
