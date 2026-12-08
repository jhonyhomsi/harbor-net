"""ICMP reachability driver (read-only).

Uses the system ``ping`` binary by default, because unprivileged raw sockets
are often unavailable in containers. ``icmplib`` is used only if it is
importable AND raw sockets are permitted.
"""
from __future__ import annotations

import ipaddress
import re
import shutil
import subprocess
from typing import Any

from . import register
from .base import DeviceProbe, ReadOnlyDriver

_TIME_RE = re.compile(r"time[=<]\s*([0-9.]+)\s*ms")
_PING = shutil.which("ping") or "/usr/bin/ping"


def _is_valid_host(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return bool(re.fullmatch(r"[A-Za-z0-9._-]{1,253}", host or ""))


@register
class IcmpDriver(ReadOnlyDriver):
    """One ICMP echo request per probe. Never writes anything."""

    name = "icmp"
    supported_reads = ("ping",)

    def _ping_once(self) -> DeviceProbe:
        deadline = max(1, int(round(self.timeout)))
        count = str(int(self.opts.get("count", 1)))
        cmd = [_PING, "-n", "-c", count, "-W", str(deadline), self.host]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=deadline * int(count) + 2,
            )
        except subprocess.TimeoutExpired:
            return DeviceProbe(
                host=self.host,
                reachable=False,
                source="live:icmp",
                error="ping timed out after %ss" % deadline,
            )
        except (OSError, ValueError) as exc:
            return DeviceProbe(
                host=self.host,
                reachable=False,
                source="live:icmp",
                error="ping failed to run: %s" % exc,
            )

        out = (proc.stdout or "") + (proc.stderr or "")
        match = _TIME_RE.search(out)
        latency = float(match.group(1)) if match else None
        ok = proc.returncode == 0
        return DeviceProbe(
            host=self.host,
            reachable=ok,
            source="live:icmp",
            latency_ms=latency,
            error=None if ok else (out.strip().splitlines()[-1] if out.strip() else "no reply"),
            extra={"transport": "ping", "returncode": proc.returncode},
        )

    def probe(self) -> DeviceProbe:
        if not _is_valid_host(self.host):
            return DeviceProbe(
                host=self.host,
                reachable=False,
                source="live:icmp",
                error="invalid host",
            )
        return self._ping_once()

    def read(self, op: str, **kwargs: Any) -> dict[str, Any]:
        if op == "ping":
            return self.probe().to_dict()
        return super().read(op, **kwargs)
