"""Choose a driver for an inventory device and probe it live.

Policy: only devices listed in the inventory are probed, and only when live
probing is enabled (HARBOR_LIVE=1). There is no substitute data: a failed
probe is reported as unreachable with the real error text.
"""
from __future__ import annotations

import os
from typing import Any

from app.inventory import DeviceEntry, Inventory, InventoryError, load_inventory

from . import REGISTRY, get_driver
from .base import DeviceProbe, ReadOnlyDriver

LIVE_DISABLED_MSG = "live probing is disabled (set HARBOR_LIVE=1)"


class DeviceNotInInventory(LookupError):
    """The requested device is not in the inventory (or there is no inventory)."""


class LiveProbingDisabled(RuntimeError):
    """Live probing is off (HARBOR_LIVE != 1)."""


def live_enabled() -> bool:
    """Live probing is opt-in via HARBOR_LIVE=1."""
    return os.environ.get("HARBOR_LIVE", "0") == "1"


# Inventory `refs:` keys -> the driver kwarg that names the env var holding
# the secret. Only the NAME travels; the value is read from the environment
# inside the driver and is never logged or returned by the API.
REF_TO_OPT: dict[str, str] = {
    "snmp_community": "community_env",
    "community": "community_env",
    "ssh_username": "username_env",
    "ssh_user": "username_env",
    "ssh_password": "password_env",
    "ssh_pass": "password_env",
}


def driver_kwargs(entry: Any) -> dict[str, Any]:
    """Build driver kwargs from an inventory entry's options and refs.

    `options` is passed through untouched. Each recognised `refs` key is
    translated into the driver's `*_env` kwarg so a device can point at its
    own environment variable instead of the driver-wide default.
    """
    kwargs: dict[str, Any] = dict(getattr(entry, "options", {}) or {})
    for ref_key, env_name in (getattr(entry, "refs", {}) or {}).items():
        opt = REF_TO_OPT.get(str(ref_key).lower())
        if opt and env_name:
            kwargs[opt] = str(env_name)
    return kwargs


def unmapped_refs(entry: Any) -> list[str]:
    """Refs keys this resolver does not know how to hand to a driver."""
    return sorted(
        str(k)
        for k in (getattr(entry, "refs", {}) or {})
        if str(k).lower() not in REF_TO_OPT
    )


def safe_load_inventory() -> tuple[Inventory | None, str | None]:
    try:
        return load_inventory(), None
    except InventoryError as exc:
        return None, str(exc)


def _require_live() -> None:
    if not live_enabled():
        raise LiveProbingDisabled(LIVE_DISABLED_MSG)


def _entry_for(device_name: str) -> DeviceEntry:
    inv, err = safe_load_inventory()
    entry = inv.by_name(device_name) if inv is not None else None
    if entry is None:
        detail = "device %r not in inventory" % device_name
        if err:
            detail += " (%s)" % err
        raise DeviceNotInInventory(detail)
    return entry


def _build_driver(entry: DeviceEntry) -> ReadOnlyDriver:
    cls = get_driver(entry.driver)
    return cls(entry.host, timeout=entry.timeout, **driver_kwargs(entry))


def driver_for(device_name: str, host: str | None = None) -> ReadOnlyDriver:
    """Return the live driver for an inventory device.

    Raises LiveProbingDisabled or DeviceNotInInventory; ``host`` is accepted
    for compatibility and ignored (the inventory host is authoritative).
    """
    _require_live()
    return _build_driver(_entry_for(device_name))


def _probe_entry(entry: DeviceEntry) -> DeviceProbe:
    source = "live:%s" % entry.driver
    missing = [env for env in (entry.refs or {}).values() if not os.environ.get(env)]
    if missing:
        return DeviceProbe(
            host=entry.host,
            reachable=False,
            source=source,
            error="credential env var(s) not set: %s" % ", ".join(sorted(missing)),
        )
    try:
        return _build_driver(entry).probe()
    except Exception as exc:  # report the real failure, never substitute data
        return DeviceProbe(
            host=entry.host,
            reachable=False,
            source=source,
            error="%s: %s" % (type(exc).__name__, exc),
        )


def probe_device(device_name: str, host: str | None = None) -> DeviceProbe:
    """Probe one inventory device live. ``host`` is ignored (inventory wins)."""
    _require_live()
    return _probe_entry(_entry_for(device_name))


def probe_all() -> list[dict[str, Any]]:
    """Probe every inventory device. Empty list when there is no inventory."""
    _require_live()
    inv, _err = safe_load_inventory()
    if inv is None:
        return []
    results: list[dict[str, Any]] = []
    for entry in inv.devices:
        item = _probe_entry(entry).to_dict()
        item["device"] = entry.name
        results.append(item)
    return results


def status_report() -> dict[str, Any]:
    """Summary of the driver layer for /api/health and the UI source badge."""
    inv, err = safe_load_inventory()
    return {
        "live_enabled": live_enabled(),
        "drivers_available": sorted(REGISTRY),
        "inventory_path": inv.path if inv else None,
        "inventory_devices": len(inv.devices) if inv else 0,
        "inventory_error": err,
        "write_path": "disabled",
    }
