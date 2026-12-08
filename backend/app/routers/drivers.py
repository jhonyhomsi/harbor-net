"""Read-only driver endpoints: layer status and per-device probing.

No endpoint in this module can change a device. The driver base class makes
writes raise, and the SSH/SNMP drivers have no config path at all. Devices
are taken from the inventory file only; there is no substitute data.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.drivers import available
from app.drivers.resolver import (
    LIVE_DISABLED_MSG,
    DeviceNotInInventory,
    LiveProbingDisabled,
    live_enabled,
    probe_all as resolver_probe_all,
    probe_device,
    status_report,
)
from app.inventory import InventoryError, load_inventory, missing_refs

router = APIRouter(prefix="/api/drivers", tags=["drivers"])


@router.get("/status")
def drivers_status() -> dict[str, Any]:
    """What the driver layer can do right now."""
    report = status_report()
    report["drivers"] = available()
    try:
        inv = load_inventory()
        report["inventory"] = [
            {
                "name": d.name,
                "host": d.host,
                "driver": d.driver,
                "group": d.group,
                "timeout": d.timeout,
                "ref_names": sorted(d.refs.values()),
            }
            for d in inv.devices
        ]
        report["missing_credentials"] = missing_refs(inv)
    except InventoryError as exc:
        report["inventory"] = []
        report["inventory_path"] = None
        report["inventory_devices"] = 0
        report["inventory_error"] = str(exc)
        report["missing_credentials"] = {}
    return report


@router.get("/probe/{device_name}")
def probe_one(device_name: str) -> dict[str, Any]:
    """Probe a single inventory device live."""
    try:
        probe = probe_device(device_name)
    except LiveProbingDisabled:
        raise HTTPException(status_code=409, detail=LIVE_DISABLED_MSG) from None
    except DeviceNotInInventory as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    out = probe.to_dict()
    out["device"] = device_name
    out["live_enabled"] = live_enabled()
    return out


@router.get("/probe")
def probe_all(limit: int = 10) -> dict[str, Any]:
    """Probe the first N inventory devices live. Read-only."""
    try:
        results = resolver_probe_all()
    except LiveProbingDisabled:
        raise HTTPException(status_code=409, detail=LIVE_DISABLED_MSG) from None
    if limit >= 0:
        results = results[:limit]
    return {
        "live_enabled": live_enabled(),
        "checked": len(results),
        "reachable": sum(1 for r in results if r.get("reachable")),
        "results": results,
    }
