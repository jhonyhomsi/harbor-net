"""Probe every inventory device for real and upsert its devices row.

A devices row exists only because a real probe of an inventory device
created it. Read-only towards the network: this module probes, and writes
only to the local SQLite console database, never to a device.
"""
from __future__ import annotations

from typing import Any

from app.db import execute, query
from app.drivers import REGISTRY, get_driver
from app.drivers.base import utc_now_iso
from app.drivers.resolver import LiveProbingDisabled, driver_kwargs, live_enabled
from app.inventory import inventory_path, load_inventory

LIVE_DISABLED_DETAIL = "live probing is disabled (set HARBOR_LIVE=1)"

VALID_GROUPS = (
    "firewall",
    "switch",
    "ap",
    "controller",
    "ssid",
    "server",
    "cctv",
    "nvr",
    "laptop_group",
    "site",
)


def probe_entry(entry: Any) -> dict[str, Any]:
    """Run the entry's real driver once. Never raises; errors are reported."""
    out: dict[str, Any] = {
        "name": entry.name,
        "host": entry.host,
        "driver": entry.driver,
        "attempted": False,
        "reachable": False,
        "latency_ms": None,
        "polled_at": None,
        "probe_source": None,
        "probe_error": None,
    }
    if entry.driver not in REGISTRY:
        out["probe_error"] = "unknown driver %r" % entry.driver
        return out
    out["attempted"] = True
    try:
        cls = get_driver(entry.driver)
        drv = cls(entry.host, timeout=entry.timeout, **driver_kwargs(entry))
        probe = drv.probe()
        out["reachable"] = bool(probe.reachable)
        out["latency_ms"] = probe.latency_ms
        out["polled_at"] = probe.polled_at
        out["probe_source"] = probe.source
        out["probe_error"] = None if probe.reachable else (
            probe.error or "probe reported unreachable"
        )
    except Exception as exc:  # report the real error, never 500
        out["probe_error"] = "%s: %s" % (type(exc).__name__, exc)
    return out


def _empty() -> dict[str, Any]:
    return {
        "synced": 0,
        "created": 0,
        "updated": 0,
        "reachable": 0,
        "unreachable": 0,
        "results": [],
    }


def sync_inventory() -> dict[str, Any]:
    """Probe every inventory device and upsert one devices row per device."""
    if not live_enabled():
        raise LiveProbingDisabled(LIVE_DISABLED_DETAIL)
    if inventory_path() is None:
        return _empty()

    inv = load_inventory()
    out = _empty()

    for entry in inv.devices:
        probe = probe_entry(entry)
        reachable = probe["reachable"]
        status = "up" if reachable else "down"
        now = probe["polled_at"] or utc_now_iso()
        group = entry.group if entry.group in VALID_GROUPS else "server"
        if reachable:
            detail = "%s via %s, %s ms" % (entry.host, entry.driver, probe["latency_ms"])
        else:
            detail = "%s via %s, no reply" % (entry.host, entry.driver)

        existing = query(
            "SELECT status, down_since FROM devices WHERE name = ?", (entry.name,)
        )
        if existing:
            previous = existing[0]["status"]
            if reachable:
                down_since = None
            elif previous == "down" and existing[0]["down_since"]:
                down_since = existing[0]["down_since"]
            else:
                down_since = now
            execute(
                "UPDATE devices SET group_name = ?, status = ?, ip = ?, detail = ?, "
                "last_reply = CASE WHEN ? THEN ? ELSE last_reply END, "
                "down_since = ?, probe_error = ?, scheduled_off = 0 WHERE name = ?",
                (
                    group, status, entry.host, detail,
                    1 if reachable else 0, now,
                    down_since, probe["probe_error"], entry.name,
                ),
            )
            action = "updated"
            out["updated"] += 1
        else:
            previous = None
            execute(
                "INSERT INTO devices (name, group_name, label, status, ip, detail, "
                "last_reply, down_since, probe_error, scheduled_off) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
                (
                    entry.name, group, entry.name, status, entry.host, detail,
                    now if reachable else None,
                    None if reachable else now,
                    probe["probe_error"],
                ),
            )
            action = "created"
            out["created"] += 1

        execute(
            "INSERT INTO activity (happened_at, summary, changed, kind) "
            "VALUES (?, ?, 0, 'setup')",
            (
                now,
                "Inventory sync probed %s (%s): %s"
                % (entry.name, entry.host, "reachable" if reachable else "no reply"),
            ),
        )

        out["results"].append({
            "name": entry.name,
            "host": entry.host,
            "driver": entry.driver,
            "action": action,
            "reachable": reachable,
            "latency_ms": probe["latency_ms"],
            "status": status,
            "previous_status": previous,
            "probe_error": probe["probe_error"],
        })

    out["synced"] = len(out["results"])
    out["reachable"] = sum(1 for r in out["results"] if r["reachable"])
    out["unreachable"] = out["synced"] - out["reachable"]
    return out
