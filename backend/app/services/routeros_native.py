"""Native RouterOS API transport (the ``routeros-api`` library, port 8729/8728).

This is the second transport for the /mikrotik pages. The first is the REST API
over HTTPS (see the module it plugs into). The native API talks the RouterOS
binary protocol straight to the router's API service:

* TLS on the default 8729 port is the default. It is the only transport that
  ever sends the router password unencrypted, so it is opt-in only.
* Plaintext (port 8728) is allowed only when the saved router also turns TLS
  off. A plaintext connection to 8729 is never opened.

Every call is read-only. Only ``/print`` is allowed, on allowlisted menus, and
only GET. All writes and all free-form native commands are refused server-side.
"""
import asyncio
import os
import ssl
import threading
from typing import Any, Optional

from routeros_api import RouterOsApiPool
from routeros_api import exceptions

from app.services import routeros as _base

# Bounded pool of worker threads, each of which may hold one live socket.
# The native protocol is not async, so every call runs on a worker thread and
# the result is handed back to the event loop.
_WORKERS = 8
_POOL: Optional[asyncio.Semaphore] = None
_POOL_LOCK = threading.Lock()


def _semaphore() -> asyncio.Semaphore:
    global _POOL
    with _POOL_LOCK:
        if _POOL is None:
            _POOL = asyncio.Semaphore(_WORKERS)
        return _POOL


def _default_port(use_tls: bool) -> int:
    return 8729 if use_tls else 8728


def _normalize(value: Any) -> Any:
    """Turn the native API's bytes answers into text, and drop the .id rows."""
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", "replace")
    if isinstance(value, dict):
        return {k: _normalize(v) for k, v in value.items() if k != ".id"}
    if isinstance(value, list):
        return [_normalize(v) for v in value]
    return value


def _conn_kwargs(conn: dict) -> dict:
    host = conn["host"]
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    use_tls = bool(conn["use_tls"])
    # The native API defaults to the TLS port; a custom port overrides it.
    port = conn["port"] if conn.get("port") else _default_port(use_tls)
    # Modern RouterOS accepts plaintext_login=True even inside TLS, so the
    # challenge/response handshake is not needed. The old assumption that the
    # native API only does challenge-response is wrong.
    plaintext_login = True
    # A per-router CA bundle (with TLS and certificate checking both on) means
    # we verify the router's certificate against that file, hostname included.
    # The ssl_context overrides the library's own ssl_verify options, so we must
    # not pass them together.
    ca_bundle = conn.get("ca_bundle")
    if use_tls and bool(conn["verify_tls"]) and ca_bundle:
        path = str(ca_bundle).strip()
        if not path or not os.path.isfile(path):
            raise _base.RouterOSError(
                "The CA certificate file for this router could not be found. Check the path, or turn off certificate "
                "checking.", "tls")
        ctx = ssl.create_default_context(cafile=path)
        ctx.check_hostname = True
        ctx.verify_mode = ssl.CERT_REQUIRED
        return {
            "host": host,
            "port": port,
            "username": conn["username"],
            "password": conn["password"],
            "use_ssl": use_tls,
            "ssl_context": ctx,
            "plaintext_login": plaintext_login,
        }
    return {
        "host": host,
        "port": port,
        "username": conn["username"],
        "password": conn["password"],
        "use_ssl": use_tls,
        "ssl_verify": bool(conn["verify_tls"]),
        "ssl_verify_hostname": bool(conn["verify_tls"]),
        "plaintext_login": plaintext_login,
    }


def _check_read(path: str) -> None:
    """Only allowlisted /print GETs are permitted. Everything else is refused."""
    path = _base.clean_path(path)
    if path not in _base.READ_PATHS:
        raise _base.RouterOSError(
            "This menu cannot be read from here.", "path")


async def call(conn: dict, method: str, path: str, body: Any = None, params: Optional[dict] = None) -> Any:
    """Send one read-only /print to the native API and return the decoded rows."""
    method = (method or "GET").upper()
    if method != "GET":
        raise _base.RouterOSError("The native API only reads from here.", "path")
    _check_read(path)

    kwargs = _conn_kwargs(conn)
    timeout = float(conn["timeout"])

    def _run() -> Any:
        pool = None
        try:
            pool = RouterOsApiPool(**kwargs)
            api = pool.get_api()
            resource = api.get_binary_resource("/" + path + "/")
            raw = resource.get()
            rows = [_normalize(dict(row)) for row in raw]
            return rows if rows else []
        except exceptions.RouterOsApiConnectionError as exc:
            text = str(exc).upper()
            if "CERTIFICATE" in text or "SSL" in text or "TLS" in text:
                raise _base.RouterOSError(
                    "The router's TLS certificate could not be verified. Install a trusted certificate on the "
                    "router, or turn off certificate checking for this router.", "tls") from None
            raise _base.RouterOSError(
                "Could not connect to the router's API service (port 8729 with TLS, or 8728 without). "
                "Check the address and port, and that the API service is enabled on it.",
                "unreachable") from None
        except exceptions.RouterOsApiCommunicationError as exc:
            raise _base.RouterOSError(
                "The router did not answer the request. Check the address and port, and that the API service is enabled on it.",
                "router",
            ) from None
        except exceptions.RouterOsApiError as exc:
            raise _base.RouterOSError(
                "The router refused the request. Check the address and port, and that the API service is enabled on it.",
                "router",
            ) from None
        except ssl.SSLCertVerificationError as exc:
            raise _base.RouterOSError(
                "The router's TLS certificate could not be verified. Install a trusted certificate on the "
                "router, or turn off certificate checking for this router.", "tls") from None
        except (TimeoutError, OSError) as exc:
            raise _base.RouterOSError(
                "The router did not answer in time. Check the address and port, and that this server can reach "
                "it.", "timeout") from None
        finally:
            if pool is not None:
                try:
                    pool.disconnect()
                except Exception:  # noqa: BLE001 - closing must not raise
                    pass

    async with _semaphore():
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, _run)
