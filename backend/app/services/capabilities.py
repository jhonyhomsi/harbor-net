"""What each console feature needs before it can run, for the setup panel.

Reports env var NAMES and booleans only, never a credential value.
"""
from __future__ import annotations

from typing import Any

from app.drivers.resolver import live_enabled
from app.errors import NEEDS_CONNECTION, READ_ONLY, SETUP_REQUIRED
from app.services.tools import PORT_DRIVERS, SETUP_HINT, inventory_state, missing_env_names

READY = "ready"


def _feature(key: str, label: str, state: str, message: str, next_step: str) -> dict[str, Any]:
    return {"key": key, "label": label, "state": state, "message": message, "next_step": next_step}


def capabilities() -> dict[str, Any]:
    live = live_enabled()
    inv, _err = inventory_state()
    devices = list(inv.devices) if inv is not None else []
    probe_ok = live and bool(devices)

    missing: list[str] = []
    if not live:
        missing.append("live probing is off (HARBOR_LIVE is not 1)")
    if not devices:
        missing.append("the inventory has no devices")
    gap = " and ".join(missing)

    features = []
    if probe_ok:
        features.append(_feature("devices", "Device status", READY,
            "Live probing is on and %d inventory device(s) are polled." % len(devices),
            "Open the device list to see their status."))
        features.append(_feature("ping_sweep", "Ping sweep", READY,
            "Ping sweep will ping all %d inventory device(s)." % len(devices),
            "Run a ping sweep from the console."))
    else:
        features.append(_feature("devices", "Device status", SETUP_REQUIRED,
            "Device status needs setup: %s." % gap, SETUP_HINT))
        features.append(_feature("ping_sweep", "Ping sweep", SETUP_REQUIRED,
            "Ping sweep needs setup: %s." % gap, SETUP_HINT))

    port_devices = [d for d in devices if d.driver in PORT_DRIVERS]
    ready_ports = [d for d in port_devices if not missing_env_names(d)]
    if live and ready_ports:
        features.append(_feature("switch_port_status", "Switch port status", READY,
            "Port status can be read from %s." % ", ".join(d.name for d in ready_ports),
            "Ask for the port status of one of those switches."))
    else:
        why: list[str] = []
        if not live:
            why.append("live probing is off (HARBOR_LIVE is not 1)")
        if not port_devices:
            why.append("no inventory device uses driver snmp or ssh")
        elif not ready_ports:
            names = sorted({n for d in port_devices for n in missing_env_names(d)})
            why.append("these env vars are not set: %s" % ", ".join(names))
        features.append(_feature("switch_port_status", "Switch port status", SETUP_REQUIRED,
            "Switch port status needs setup: %s." % " and ".join(why),
            "Add a switch with driver snmp or ssh in Device setup, put its credential env var "
            "names under refs, export them and start the server with HARBOR_LIVE=1."))

    features.append(_feature("agent_chat", "Agent chat", NEEDS_CONNECTION,
        "No agent model is connected to this console, so chat cannot reply.",
        "Device monitoring, ping sweep and port status work without it."))
    features.append(_feature("vouchers", "Guest vouchers", NEEDS_CONNECTION,
        "Guest vouchers need a connection to the Wi-Fi controller.",
        "This build has no controller connector, so no codes are issued."))
    features.append(_feature("apply", "Apply approved changes", READ_ONLY,
        "This console never writes to a device.",
        "After approving a change, run its command on the device yourself."))

    return {
        "live_enabled": live,
        "inventory_devices": len(devices),
        "inventory_path": inv.path if inv is not None else None,
        "features": features,
    }
