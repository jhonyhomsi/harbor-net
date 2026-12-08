"""Small client for the RouterOS v7 REST API (https://<router>/rest).

One request per call, signed in with the router's own username and password.
Nothing is cached and nothing is retried: every answer is what the router
said just now, and every failure is reported as a failure.
"""
import re
from typing import Any, Optional

import httpx

SEGMENT_RE = re.compile(r"^[A-Za-z0-9*][A-Za-z0-9*._-]{0,63}$")
TRANSPORT: Optional[httpx.AsyncBaseTransport] = None  # replaced by the tests

# The only native-API paths the server will ever read. Every other native call
# (any write, any free-form command) is refused before a socket is opened.
READ_PATHS = {
    "system/identity", "system/resource", "system/clock", "system/package",
    "user", "ip/service", "certificate", "system/scheduler", "system/script",
    "log", "interface", "interface/ethernet", "interface/wireless",
    "interface/wifi", "interface/wireless/registration-table",
    "interface/list/member", "interface/bridge", "interface/bridge/port",
    "interface/bridge/vlan", "interface/bridge/host", "interface/vlan",
    "ip/address", "ip/route", "ip/arp", "ip/neighbor", "ip/pool",
    "ip/dhcp-server", "ip/dhcp-server/network", "ip/dhcp-server/lease",
    "ip/dhcp-client", "ip/dns", "ip/dns/static", "ip/firewall/filter",
    "ip/firewall/nat", "ip/firewall/mangle", "ip/firewall/address-list",
    "ip/firewall/connection", "queue/simple", "queue/tree",
    "interface/wireguard", "interface/wireguard/peers", "ppp/secret",
    "ppp/active", "ip/hotspot/user", "ip/hotspot/active",
}


class RouterOSError(Exception):
    """kind: timeout | unreachable | tls | auth | router | path"""

    def __init__(self, message: str, kind: str = "router", status: int = 0):
        super().__init__(message)
        self.message = message
        self.kind = kind
        self.status = status


def clean_path(path: Any) -> str:
    parts = str(path).strip().strip("/").split("/")
    if len(parts) > 8 or any(not SEGMENT_RE.match(part) for part in parts):
        raise RouterOSError("That is not a valid RouterOS menu path.", "path")
    return "/".join(parts)


def base_url(conn: dict) -> str:
    host = conn["host"]
    if ":" in host:
        host = f"[{host}]"
    scheme = "https" if conn["use_tls"] else "http"
    return f"{scheme}://{host}:{conn['port']}/rest"


def _router_message(response: httpx.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        return response.text.strip()[:200]
    if isinstance(data, dict):
        return str(data.get("detail") or data.get("message") or data.get("error") or "")[:300]
    return ""


async def call(conn: dict, method: str, path: str, body: Any = None, params: Optional[dict] = None) -> Any:
    """Send one request to the router and return the decoded answer.

    Dispatches on the saved router's transport. Writes are refused for both
    transports; the native transport additionally allows only allowlisted
    /print reads.
    """
    transport = str(conn.get("transport") or "rest")
    if transport == "native_api":
        # The native transport is read-only. Refuse every write here, before
        # the native module is imported and before a socket is opened.
        method = method.upper()
        if method != "GET":
            raise RouterOSError("The native API only reads from here.", "method")
        from app.services import routeros_native
        return await routeros_native.call(conn, method, path, body, params)
    url = base_url(conn) + "/" + clean_path(path)
    kwargs: dict[str, Any] = {
        "auth": (conn["username"], conn["password"]),
        "timeout": float(conn["timeout"]),
        "follow_redirects": False,
        "trust_env": False,
    }
    if TRANSPORT is not None:
        kwargs["transport"] = TRANSPORT
    else:
        kwargs["verify"] = bool(conn["verify_tls"]) if conn["use_tls"] else True
    try:
        async with httpx.AsyncClient(**kwargs) as client:
            response = await client.request(method.upper(), url, json=body, params=params)
    except httpx.TimeoutException:
        raise RouterOSError(
            "The router did not answer in time. Check the address and port, and that this server can reach it.",
            "timeout",
        ) from None
    except httpx.ConnectError as exc:
        text = str(exc).upper()
        if "CERTIFICATE" in text or "SSL" in text:
            raise RouterOSError(
                "The router's HTTPS certificate could not be verified. Install a trusted certificate on the "
                "router, or turn off certificate checking for this router.",
                "tls",
            ) from None
        raise RouterOSError(
            "Could not connect to the router. Check the address and port, and that the www-ssl (or www) "
            "service is enabled on it.",
            "unreachable",
        ) from None
    except httpx.HTTPError:
        raise RouterOSError("The connection to the router failed.", "unreachable") from None
    if response.status_code == 401:
        raise RouterOSError("The router rejected the username or password.", "auth", 401)
    if response.status_code >= 400:
        message = _router_message(response) or f"The router refused the request ({response.status_code})."
        raise RouterOSError(message, "router", response.status_code)
    if not response.content:
        return None
    try:
        return response.json()
    except ValueError:
        raise RouterOSError(
            "The router sent an answer that is not JSON. Is this the REST API port (RouterOS 7.1 or newer)?",
            "router",
            response.status_code,
        ) from None


async def identify(conn: dict) -> dict:
    """Name, version and board of the router: the connection test."""
    identity = await call(conn, "GET", "system/identity")
    resource = await call(conn, "GET", "system/resource")
    identity = _as_dict(identity)
    resource = _as_dict(resource)
    return {
        "identity": str(identity.get("name", "")),
        "version": str(resource.get("version", "")),
        "board": str(resource.get("board-name", "")),
        "uptime": str(resource.get("uptime", "")),
    }


def _as_dict(value: Any) -> dict:
    """A singleton menu comes back as a dict (REST) or a one-row list (native)."""
    if isinstance(value, dict):
        return value
    if isinstance(value, list) and value:
        return value[0]
    return {}
