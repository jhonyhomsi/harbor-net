"""Connect devices from the console: vantage, check, discover, save.

Check and discover send ICMP echo requests from the console host and nothing
else. Save appends one device to the inventory file on the console host. It
never contacts a device and never accepts a credential value.
"""
from __future__ import annotations

import os
import shutil
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

import app.inventory as inventory
from app.drivers import get_driver
from app.drivers.resolver import live_enabled
from app.routers.setup import live_off_blocked
from app.routers.setup_form import FILE_HEADER, HOST_RE, DeviceDraft, _device_block, _validate
from app.services.vantage import MAX_SWEEP, route_for, sweep_targets, vantage

router = APIRouter(prefix="/api/setup", tags=["setup"])

SWEEP_WORKERS = 64


class CheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host: str = ""
    timeout: float = 2.0


class DiscoverRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    network: str = ""
    timeout: float = 1.0


def _bad(errors: list[str], warnings: list[str] | None = None) -> HTTPException:
    return HTTPException(
        status_code=400,
        detail={"errors": errors, "warnings": warnings or [], "wrote_anything": False},
    )


def _known_hosts() -> dict[str, str]:
    try:
        inv = inventory.load_inventory()
    except inventory.InventoryError:
        return {}
    return {d.host: d.name for d in inv.devices}


def _ping(host: str, timeout: float) -> dict[str, Any]:
    probe = get_driver("icmp")(host, timeout=timeout).probe()
    return {
        "host": host,
        "reachable": bool(probe.reachable),
        "latency_ms": probe.latency_ms,
        "error": None if probe.reachable else (probe.error or "no reply"),
        "polled_at": probe.polled_at,
    }


def _target_file() -> Path:
    """The file the loader reads: HARBOR_INVENTORY if set, else the local file."""
    env = os.environ.get("HARBOR_INVENTORY")
    return Path(env) if env else Path(inventory.LOCAL_FILE)


@router.get("/vantage")
def setup_vantage() -> dict[str, Any]:
    """Which machine sends the probes, and what it can route to. Read-only."""
    out = vantage()
    out["live_enabled"] = live_enabled()
    out["inventory_file"] = str(_target_file())
    return out


@router.post("/check")
def setup_check(req: CheckRequest) -> dict[str, Any]:
    """Ping one address that does not have to be in the inventory."""
    host = (req.host or "").strip()
    if not host or not HOST_RE.match(host):
        raise _bad(["host %r is not a valid IP address or hostname" % host])
    if not live_enabled():
        raise live_off_blocked()
    out = _ping(host, min(max(float(req.timeout), 1.0), 10.0))
    out["source"] = "live:icmp"
    out["route"] = route_for(host)
    out["in_inventory"] = _known_hosts().get(host)
    return out


@router.post("/discover")
def setup_discover(req: DiscoverRequest) -> dict[str, Any]:
    """Ping every address of one small private network once."""
    targets, refused = sweep_targets(req.network)
    if refused:
        raise _bad([refused])
    if not live_enabled():
        raise live_off_blocked()
    timeout = min(max(float(req.timeout), 1.0), 3.0)
    known = _known_hosts()
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=SWEEP_WORKERS) as pool:
        results = list(pool.map(lambda h: _ping(h, timeout), targets))
    found = [r for r in results if r["reachable"]]
    for row in found:
        row["in_inventory"] = known.get(row["host"])
    silent = Counter(r["error"] for r in results if not r["reachable"])
    return {
        "network": req.network.strip(),
        "scanned": len(targets),
        "responded": len(found),
        "hosts": found,
        "no_reply_reasons": [{"error": e, "count": n} for e, n in silent.most_common(3)],
        "route": route_for(targets[0]),
        "seconds": round(time.monotonic() - started, 2),
        "source": "live:icmp",
        "max_sweep": MAX_SWEEP,
    }


@router.post("/devices")
def setup_save_device(draft: DeviceDraft) -> dict[str, Any]:
    """Validate one device and append it to the inventory file."""
    errors, warnings, clean = _validate(draft)
    target = _target_file()
    shadowing = (
        not os.environ.get("HARBOR_INVENTORY")
        and not target.exists()
        and Path(inventory.SHARED_FILE).exists()
    )
    if shadowing:
        errors.append(
            "%s is in use and %s does not exist; saving would hide the shared "
            "file. Copy it to %s first." % (inventory.SHARED_FILE, target.name, target.name)
        )
    if errors:
        raise _bad(errors, warnings)

    block = _device_block(clean)
    old: str | None = None
    before = 0
    if target.exists():
        old = target.read_text()
        try:
            before = len(inventory.load_inventory(target).devices)
        except inventory.InventoryError as exc:
            if "has no 'devices' list" not in str(exc):
                raise HTTPException(status_code=422, detail=str(exc)) from None
        new_text = old + ("" if (not old or old.endswith("\n")) else "\n") + block
    else:
        new_text = FILE_HEADER + block

    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".inventory_", suffix=".yml", dir=str(target.parent))
    backup: Path | None = None
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(new_text)
        try:
            after = inventory.load_inventory(tmp_name)
        except inventory.InventoryError as exc:
            raise _bad(
                ["the inventory loader rejected the new file, so nothing was saved: %s" % exc],
                warnings,
            ) from None
        if after.by_name(clean["name"]) is None or len(after.devices) != before + 1:
            raise _bad(
                ["the device could not be appended cleanly to %s (its devices: list "
                 "is not the last section), so nothing was saved" % target.name],
                warnings,
            )
        if old is not None:
            backup = Path(str(target) + ".bak")
            backup.write_text(old)
            shutil.copymode(target, tmp_name)
        else:
            os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, target)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)

    env_names = sorted(set(clean["refs"].values()))
    missing = [n for n in env_names if not os.environ.get(n)]
    steps = ["export %s='...'   # in the shell that starts the backend, then restart it" % n
             for n in missing]
    if not live_enabled():
        steps.append("Start the backend with HARBOR_LIVE=1")
    steps.append("Press Probe all and sync to read the device.")
    return {
        "ok": True,
        "device": clean,
        "warnings": warnings,
        "target_file": str(target),
        "backup_file": str(backup) if backup else None,
        "device_count": before + 1,
        "env_vars_to_export": missing,
        "next_steps": steps,
        "wrote_anything": True,
    }
