"""Saved MikroTik routers for the /mikrotik pages.

The router password is encrypted with a key kept in a file outside git
(backend/config/mikrotik.key, mode 600). It is never returned by the API.
"""
import ipaddress
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from cryptography.fernet import Fernet, InvalidToken

from app import db

BACKEND = Path(__file__).resolve().parent.parent.parent
DEFAULT_KEY_FILE = BACKEND / "config" / "mikrotik.key"
HOST_RE = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$")
PUBLIC = ("id", "name", "host", "port", "username", "timeout", "created_at", "updated_at",
          "last_test_at", "last_test_ok", "last_test_error", "identity", "version", "transport", "ca_bundle")
EDITABLE = ("name", "host", "port", "use_tls", "verify_tls", "username", "timeout", "transport", "ca_bundle")
TRANSPORTS = ("rest", "native_api")


class StoreError(ValueError):
    """A value the user entered is not acceptable. The text is shown as is."""


def key_path() -> Path:
    return Path(os.environ.get("HARBOR_MIKROTIK_KEY_FILE") or DEFAULT_KEY_FILE)


def _fernet() -> Fernet:
    path = key_path()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(Fernet.generate_key())
    return Fernet(path.read_bytes().strip())


def _text(data: dict, key: str, label: str) -> str:
    value = data.get(key)
    value = value.strip() if isinstance(value, str) else ""
    if not 1 <= len(value) <= 64:
        raise StoreError(f"{label} must be 1 to 64 characters long.")
    return value


def check_host(value: Any) -> str:
    host = value.strip() if isinstance(value, str) else ""
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    if not HOST_RE.match(host):
        raise StoreError("Enter only the router's IP address or host name, without http:// or a path.")
    return host.lower()


def _flag(data: dict, key: str) -> int:
    value = data.get(key, True)
    if not isinstance(value, bool):
        raise StoreError(f"{key} must be true or false.")
    return 1 if value else 0


def _ca_bundle(value: Any) -> Optional[str]:
    """A path to a CA bundle, or None. Empty/whitespace means "no bundle"."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise StoreError("The CA certificate file path must be text.")
    value = value.strip()
    if not value:
        return None
    if len(value) > 4096:
        raise StoreError("The CA certificate file path is too long.")
    return value


def _clean(data: dict, exclude_id: int = 0) -> dict:
    name = _text(data, "name", "Name")
    if db.query("SELECT 1 FROM mikrotik_routers WHERE name = ? AND id != ?", (name, exclude_id)):
        raise StoreError("A router with this name already exists.")
    use_tls = _flag(data, "use_tls")
    port = data.get("port")
    if port is None or port == "":
        port = 443 if use_tls else 80
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise StoreError("Port must be a number from 1 to 65535.")
    timeout = data.get("timeout", 8)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 2 <= timeout <= 30:
        raise StoreError("Timeout must be from 2 to 30 seconds.")
    transport = data.get("transport", "rest")
    transport = str(transport)
    if transport not in TRANSPORTS:
        raise StoreError("The transport must be 'rest' or 'native_api'.")
    return {"name": name, "host": check_host(data.get("host")), "port": port, "use_tls": use_tls,
            "verify_tls": _flag(data, "verify_tls"), "username": _text(data, "username", "Username"),
            "timeout": float(timeout), "transport": transport, "ca_bundle": _ca_bundle(data.get("ca_bundle"))}


def _password(value: Any) -> bytes:
    if not isinstance(value, str) or len(value) > 512:
        raise StoreError("Enter the router password (up to 512 characters).")
    return _fernet().encrypt(value.encode("utf-8"))


def _public(row: dict) -> dict:
    out = {key: row[key] for key in PUBLIC}
    out["use_tls"] = bool(row["use_tls"])
    out["verify_tls"] = bool(row["verify_tls"])
    return out


def _row(router_id: int) -> Optional[dict]:
    rows = db.query("SELECT * FROM mikrotik_routers WHERE id = ?", (router_id,))
    return rows[0] if rows else None


def list_routers() -> list[dict]:
    return [_public(r) for r in db.query("SELECT * FROM mikrotik_routers ORDER BY name COLLATE NOCASE")]


def get(router_id: int) -> Optional[dict]:
    row = _row(router_id)
    return _public(row) if row else None


def secret(router_id: int) -> Optional[dict]:
    """Connection details including the decrypted password. Server side only."""
    row = _row(router_id)
    if row is None:
        return None
    out = _public(row)
    try:
        out["password"] = _fernet().decrypt(bytes(row["password_ciphertext"])).decode("utf-8")
    except InvalidToken:
        raise StoreError("The saved password can no longer be read. Edit the router and enter it again.") from None
    return out


def create(data: dict) -> dict:
    c = _clean(data)
    router_id = db.execute(
        "INSERT INTO mikrotik_routers (name, host, port, use_tls, verify_tls, username, timeout, transport, password_ciphertext, ca_bundle) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (c["name"], c["host"], c["port"], c["use_tls"], c["verify_tls"], c["username"], c["timeout"],
         c["transport"], _password(data.get("password")), c["ca_bundle"]),
    )
    return get(router_id)


def update(router_id: int, data: dict) -> Optional[dict]:
    row = _row(router_id)
    if row is None:
        return None
    merged = {key: row[key] for key in EDITABLE}
    merged["use_tls"] = bool(row["use_tls"])
    merged["verify_tls"] = bool(row["verify_tls"])
    merged.update({k: v for k, v in data.items() if k in EDITABLE and v is not None})
    c = _clean(merged, exclude_id=router_id)
    cipher = _password(data["password"]) if data.get("password") else bytes(row["password_ciphertext"])
    db.execute(
        "UPDATE mikrotik_routers SET name = ?, host = ?, port = ?, use_tls = ?, verify_tls = ?, username = ?, "
        "timeout = ?, password_ciphertext = ?, ca_bundle = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (c["name"], c["host"], c["port"], c["use_tls"], c["verify_tls"], c["username"], c["timeout"], cipher,
         c["ca_bundle"], router_id),
    )
    return get(router_id)


def delete(router_id: int) -> bool:
    if _row(router_id) is None:
        return False
    db.execute("DELETE FROM mikrotik_routers WHERE id = ?", (router_id,))
    return True


def record_test(router_id: int, ok: bool, error: str = "", identity: str = "", version: str = "") -> None:
    now = datetime.now(timezone.utc).isoformat()
    if ok:
        db.execute(
            "UPDATE mikrotik_routers SET last_test_at = ?, last_test_ok = 1, last_test_error = NULL, "
            "identity = ?, version = ? WHERE id = ?",
            (now, identity, version, router_id),
        )
    else:
        db.execute(
            "UPDATE mikrotik_routers SET last_test_at = ?, last_test_ok = 0, last_test_error = ? WHERE id = ?",
            (now, error[:300], router_id),
        )


def audit(username: str, router: dict, method: str, path: str, summary: str, ok: bool, error: str = "") -> None:
    db.execute(
        "INSERT INTO mikrotik_audit (username, router_id, router_name, method, path, summary, ok, error) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (username, router.get("id"), router.get("name"), method, path, summary[:500], 1 if ok else 0, error[:300] or None),
    )


def list_audit(router_id: int, limit: int = 100) -> list[dict]:
    return db.query(
        "SELECT at, username, method, path, summary, ok, error FROM mikrotik_audit "
        "WHERE router_id = ? ORDER BY id DESC LIMIT ?",
        (router_id, limit),
    )
