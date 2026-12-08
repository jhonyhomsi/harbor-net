"""Background polling of the real inventory devices (read-only probes).

poll_once() runs one sync_inventory() cycle with the real drivers. When live
probing is disabled (HARBOR_LIVE != 1) it raises LiveProbingDisabled and the
background loop does nothing.
"""
import asyncio
import logging
import os

from app.drivers.resolver import LiveProbingDisabled, live_enabled
from app.services.sync import sync_inventory

log = logging.getLogger("harbor.poller")

POLL_SECONDS = int(os.environ.get("HARBOR_POLL_SECONDS", "30"))
POLLER_DISABLED = os.environ.get("HARBOR_POLLER_DISABLED") == "1"


def poll_once() -> dict:
    """Probe every inventory device once. Blocking."""
    if not live_enabled():
        raise LiveProbingDisabled("live probing is disabled (set HARBOR_LIVE=1)")
    result = sync_inventory()
    result["recovered"] = [
        r["name"]
        for r in result.get("results", [])
        if r.get("previous_status") is not None
        and r.get("previous_status") != "up"
        and r.get("status") == "up"
    ]
    return result


async def poller_loop(interval_seconds: int) -> None:
    if POLLER_DISABLED:
        return
    while True:
        await asyncio.sleep(interval_seconds)
        if not live_enabled():
            continue
        try:
            result = await asyncio.to_thread(poll_once)
            log.info(
                "poller: synced=%s reachable=%s unreachable=%s recovered=%s",
                result.get("synced"), result.get("reachable"),
                result.get("unreachable"), result.get("recovered"),
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("poller: cycle failed")
