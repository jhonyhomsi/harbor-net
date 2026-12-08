"""Setup and readiness endpoints for connecting real devices.

Read-only and secret-free by construction:

* nothing here writes the inventory file - you edit it on disk yourself;
* no endpoint accepts a credential over HTTP;
* credentials are referenced by environment-variable NAME only, and the API
  reports *whether* a variable is set, never its value.
"""
from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, HTTPException

from app.db import query
from app.drivers import REGISTRY, available
from app.drivers.resolver import LiveProbingDisabled, live_enabled, unmapped_refs
from app.inventory import (
    EXAMPLE_FILE,
    LOCAL_FILE,
    InventoryError,
    inventory_path,
    load_inventory,
)
from app.services.capabilities import capabilities as _capabilities
from app.errors import SETUP_REQUIRED, action_blocked
from app.services.sync import probe_entry, sync_inventory

router = APIRouter(prefix="/api/setup", tags=["setup"])


def live_off_blocked() -> HTTPException:
    """409 setup_required: live probing is switched off."""
    return action_blocked(
        SETUP_REQUIRED,
        "devices",
        "Live probing is switched off, so no device was contacted.",
        "Start the server with HARBOR_LIVE=1, then try again.",
        missing=["HARBOR_LIVE is not set to 1"],
    )


def no_devices_blocked() -> HTTPException:
    """409 setup_required: no inventory file, or one with no devices."""
    return action_blocked(
        SETUP_REQUIRED,
        "devices",
        "The inventory has no devices yet.",
        "Add a device with the form in Device setup, paste the YAML into "
        "backend/config/inventory.local.yml, then try again.",
        missing=["no device in the inventory"],
    )


def load_inventory_or_block():
    """Load the inventory for an action that needs devices.

    Missing file / no devices -> 409 setup_required. A file that exists but
    is malformed -> 422 with the real parse error text.
    """
    if inventory_path() is None:
        raise no_devices_blocked()
    try:
        inv = load_inventory()
    except InventoryError as exc:
        if "has no 'devices' list" in str(exc):
            raise no_devices_blocked() from None
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if not inv.devices:
        raise no_devices_blocked()
    return inv

# group values the devices table and the UI actually render
KNOWN_GROUPS = (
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


def _readiness(entry: Any) -> dict[str, Any]:
    """Can this inventory entry be probed right now, and if not, why not."""
    env_names = sorted(set(entry.refs.values()))
    missing = sorted(n for n in env_names if not os.environ.get(n))
    present = sorted(n for n in env_names if os.environ.get(n))
    problems: list[str] = []

    if entry.driver not in REGISTRY:
        problems.append(
            "unknown driver %r - known drivers: %s"
            % (entry.driver, ", ".join(available()))
        )
    if missing:
        problems.append(
            "these environment variables are not set: " + ", ".join(missing)
        )
    stray = unmapped_refs(entry)
    if stray:
        problems.append(
            "refs keys the resolver cannot pass to a driver: " + ", ".join(stray)
        )
    if entry.group and entry.group not in KNOWN_GROUPS:
        problems.append(
            "group %r is not one the UI renders (%s)"
            % (entry.group, ", ".join(KNOWN_GROUPS))
        )

    return {
        "name": entry.name,
        "host": entry.host,
        "driver": entry.driver,
        "group": entry.group,
        "site": entry.site,
        "timeout": entry.timeout,
        "credential_env_names": env_names,
        "credentials_set": present,
        "credentials_missing": missing,
        "ready": not problems,
        "problems": problems,
    }


@router.get("/inventory")
def setup_inventory() -> dict[str, Any]:
    """Everything needed to see whether live devices are wired up correctly."""
    out: dict[str, Any] = {
        "live_enabled": live_enabled(),
        "write_path": "disabled",
        "drivers_available": available(),
        "local_file": str(LOCAL_FILE),
        "local_file_exists": LOCAL_FILE.exists(),
        "example_file": str(EXAMPLE_FILE),
        "using_example_placeholders": False,
        "inventory_path": None,
        "inventory_error": None,
        "device_count": 0,
        "ready_count": 0,
        "devices": [],
        "next_step": "",
    }

    path = inventory_path()
    if path is None:
        try:
            load_inventory()
        except InventoryError as exc:
            out["inventory_error"] = str(exc)
        else:
            out["inventory_error"] = "no inventory file found"
        out["next_step"] = (
            "add a device: create %s (use the add-device form or copy %s)"
            % (LOCAL_FILE, EXAMPLE_FILE.name)
        )
        return out

    out["inventory_path"] = str(path)
    out["using_example_placeholders"] = str(path) == str(EXAMPLE_FILE)
    try:
        inv = load_inventory()
    except InventoryError as exc:
        out["inventory_error"] = str(exc)
        out["next_step"] = "fix the inventory file: %s" % exc
        return out

    devices = [_readiness(d) for d in inv.devices]
    errors = {
        r["name"]: r["probe_error"]
        for r in query("SELECT name, probe_error FROM devices")
    }
    for d in devices:
        d["probe_error"] = errors.get(d["name"])
    out["device_count"] = len(devices)
    out["devices"] = devices
    out["ready_count"] = sum(1 for d in devices if d["ready"])

    needed = sorted({n for d in devices for n in d["credentials_missing"]})
    if out["using_example_placeholders"]:
        out["next_step"] = (
            "you are still on the example placeholders - create %s with your "
            "real devices (that filename is gitignored)" % LOCAL_FILE.name
        )
    elif needed:
        out["next_step"] = (
            "export these environment variables, then restart the backend: "
            + ", ".join(needed)
        )
    elif not live_enabled():
        out["next_step"] = (
            "set HARBOR_LIVE=1 and restart the backend to probe real devices"
        )
    else:
        out["next_step"] = (
            "live probing is on - POST /api/setup/probe/{name} to test a device"
        )
    return out


@router.get("/env")
def setup_env() -> dict[str, Any]:
    """Which Harbor environment variables are set. Names and booleans only."""
    names = (
        "HARBOR_LIVE",
        "HARBOR_INVENTORY",
        "HARBOR_SSH_USER",
        "HARBOR_SSH_PASS",
        "HARBOR_SNMP_COMMUNITY",
        "HARBOR_POLL_SECONDS",
        "HARBOR_POLLER_DISABLED",
    )
    known = {n: bool(os.environ.get(n)) for n in names}
    extra = sorted(
        n for n in os.environ if n.startswith("HARBOR_") and n not in known
    )
    return {
        "known": known,
        "other_harbor_vars_set": extra,
        "note": "values are never returned, only whether each name is set",
    }


@router.post("/probe/{device_name}")
def setup_probe(device_name: str) -> dict[str, Any]:
    """Probe ONE inventory device for real, on demand. Read-only."""
    if not live_enabled():
        raise live_off_blocked()
    inv = load_inventory_or_block()

    entry = inv.by_name(device_name)
    if entry is None:
        raise HTTPException(
            status_code=404,
            detail="%r is not in the inventory - known: %s"
            % (device_name, ", ".join(inv.names())),
        )

    probe = probe_entry(entry)
    return {
        "name": probe["name"],
        "host": probe["host"],
        "driver": probe["driver"],
        "attempted": probe["attempted"],
        "reachable": probe["reachable"],
        "latency_ms": probe["latency_ms"],
        "probe_source": probe["probe_source"],
        "probe_error": probe["probe_error"],
    }


@router.post("/sync")
def setup_sync() -> dict[str, Any]:
    """Probe every inventory device and upsert it into the devices table.

    Read-only towards the network: probing only. It writes to the local
    SQLite console database, never to a device.
    """
    if not live_enabled():
        raise live_off_blocked()
    load_inventory_or_block()
    try:
        return sync_inventory()
    except LiveProbingDisabled:
        raise live_off_blocked() from None


@router.get("/capabilities")
def setup_capabilities() -> dict[str, Any]:
    """Which console features are ready, and what each one still needs."""
    return _capabilities()
