"""Where this console probes from. Read-only.

Reads the console host's own addresses, routes and tailnet state with the
``ip`` and ``tailscale`` commands. Sends no packets and changes no setting.
"""
from __future__ import annotations

import ipaddress
import json
import shutil
import socket
import subprocess
from typing import Any

MAX_SWEEP = 256
CGNAT = ipaddress.ip_network("100.64.0.0/10")
VIRTUAL_PREFIXES = ("br-", "docker", "virbr", "veth", "fake", "zt")


def _run_json(cmd: list[str], timeout: float = 4.0) -> tuple[Any, str | None]:
    """Run a read-only command that prints JSON. Never raises."""
    if not shutil.which(cmd[0]):
        return None, "%s is not installed on the console host" % cmd[0]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, "%s: %s" % (type(exc).__name__, exc)
    if proc.returncode != 0:
        text = (proc.stderr or proc.stdout or "").strip()
        return None, text[:300] or "exit %d" % proc.returncode
    try:
        return json.loads(proc.stdout or "null"), None
    except ValueError as exc:
        return None, "could not parse output of %s: %s" % (cmd[0], exc)


def route_for(host: str) -> dict[str, Any] | None:
    """Kernel route lookup for an IP literal. Sends no packets."""
    try:
        ip = ipaddress.ip_address((host or "").strip())
    except ValueError:
        return None
    data, err = _run_json(["ip", "-j", "route", "get", str(ip)])
    if err or not data:
        return {"dev": None, "gateway": None, "via": "no route", "error": err or "no route"}
    row = data[0]
    dev = row.get("dev") or ""
    gateway = row.get("gateway")
    note = None
    if dev == "lo":
        via = "this machine"
    elif dev.startswith("tailscale"):
        via = "tailnet"
    elif gateway:
        via = "gateway %s" % gateway
        if ip.is_private:
            note = (
                "This private address is not on a network this machine is "
                "attached to, so it is sent to the gateway. It will only "
                "answer if that gateway can reach it."
            )
    else:
        via = "directly connected"
    return {"dev": dev or None, "gateway": gateway, "src": row.get("prefsrc"),
            "via": via, "note": note}


def sweep_targets(cidr: str) -> tuple[list[str], str | None]:
    """Addresses to ping for one network, or the reason it is refused."""
    text = (cidr or "").strip()
    try:
        net = ipaddress.ip_network(text, strict=False)
    except ValueError:
        return [], "%r is not a network like 10.200.5.0/24" % text
    if net.version != 4:
        return [], "only IPv4 networks can be swept"
    if net.num_addresses > MAX_SWEEP:
        return [], (
            "%s has %d addresses; the limit is %d (a /24). Sweep it in "
            "smaller pieces." % (net, net.num_addresses, MAX_SWEEP)
        )
    if not (net.is_private or net.subnet_of(CGNAT)):
        return [], "%s is a public range; this console only sweeps private networks" % net
    hosts = [str(h) for h in net.hosts()] or [str(net.network_address)]
    return hosts, None


def _kind(name: str) -> str:
    if name == "lo":
        return "loopback"
    if name.startswith("tailscale"):
        return "tailnet"
    if name.startswith(VIRTUAL_PREFIXES):
        return "virtual"
    return "lan"


def vantage() -> dict[str, Any]:
    """Describe the machine that sends every probe."""
    addrs, addr_err = _run_json(["ip", "-4", "-j", "addr"])
    interfaces: list[dict[str, Any]] = []
    for link in addrs or []:
        name = link.get("ifname") or ""
        for a in link.get("addr_info") or []:
            if a.get("family") != "inet" or not a.get("local"):
                continue
            net = ipaddress.ip_interface("%s/%s" % (a["local"], a.get("prefixlen", 32))).network
            interfaces.append({
                "name": name, "kind": _kind(name), "address": a["local"],
                "network": str(net), "up": link.get("operstate") != "DOWN",
            })

    default, _ = _run_json(["ip", "-4", "-j", "route", "show", "default"])
    first = (default or [{}])[0]

    tailnet: dict[str, Any] = {
        "available": False, "error": None, "hostname": None, "addresses": [],
        "advertised_by_this_host": [], "advertised_by_peers": [],
        "accept_routes": None, "accepted_routes": [],
    }
    status, ts_err = _run_json(["tailscale", "status", "--json"])
    if isinstance(status, dict):
        me = status.get("Self") or {}
        tailnet["available"] = True
        tailnet["hostname"] = me.get("HostName")
        tailnet["addresses"] = me.get("TailscaleIPs") or []
        tailnet["advertised_by_this_host"] = me.get("PrimaryRoutes") or []
        for peer in (status.get("Peer") or {}).values():
            if peer.get("PrimaryRoutes"):
                tailnet["advertised_by_peers"].append({
                    "peer": peer.get("HostName"), "online": bool(peer.get("Online")),
                    "routes": peer.get("PrimaryRoutes"),
                })
    else:
        tailnet["error"] = ts_err
    prefs, _ = _run_json(["tailscale", "debug", "prefs"])
    if isinstance(prefs, dict):
        tailnet["accept_routes"] = prefs.get("RouteAll")
    table, _ = _run_json(["ip", "-4", "-j", "route", "show", "table", "52"])
    for row in table or []:
        dst = str(row.get("dst") or "")
        if "/" in dst and not dst.endswith("/32"):
            tailnet["accepted_routes"].append(dst)

    return {
        "hostname": socket.gethostname(),
        "interfaces": interfaces,
        "interfaces_error": addr_err,
        "default_gateway": {"gateway": first.get("gateway"), "dev": first.get("dev")},
        "tailnet": tailnet,
        "max_sweep": MAX_SWEEP,
        "sends_packets": False,
    }
