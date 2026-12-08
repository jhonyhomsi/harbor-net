"""Admin accounts and browser sessions for the Harbor Net management pages.

Passwords: scrypt (standard library) with a random salt per user.
Sessions: a random token in an HttpOnly cookie; only its SHA-256 is stored.
Every request that changes something must send the session's CSRF token in
the X-CSRF-Token header.
"""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import HTTPException, Request, Response

from app import db

COOKIE_NAME = "harbor_session"
CSRF_HEADER = "x-csrf-token"
SESSION_HOURS = 12
MIN_PASSWORD_LEN = 10
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=bytes(salt), n=2**14, r=8, p=1, dklen=32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def admin_count() -> int:
    return int(db.query("SELECT COUNT(*) AS n FROM admin_users")[0]["n"])


def check_username(username: Any) -> str:
    name = username.strip() if isinstance(username, str) else ""
    if not 1 <= len(name) <= 64:
        raise HTTPException(status_code=422, detail="Enter a username (1 to 64 characters).")
    return name


def check_new_password(password: Any) -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LEN:
        raise HTTPException(
            status_code=422,
            detail=f"The password must be at least {MIN_PASSWORD_LEN} characters long.",
        )
    return password


def create_admin(username: str, password: str) -> int:
    salt = secrets.token_bytes(16)
    return db.execute(
        "INSERT INTO admin_users (username, password_salt, password_hash) VALUES (?, ?, ?)",
        (username, salt, hash_password(password, salt)),
    )


def authenticate(username: str, password: str) -> Optional[int]:
    """Return the admin id when the password matches, otherwise None."""
    rows = db.query(
        "SELECT id, password_salt, password_hash FROM admin_users WHERE username = ?",
        (username,),
    )
    if not rows:
        hash_password(password, b"0" * 16)  # same amount of work for unknown users
        return None
    row = rows[0]
    wanted = bytes(row["password_hash"])
    if hmac.compare_digest(hash_password(password, row["password_salt"]), wanted):
        return int(row["id"])
    return None


def set_password(user_id: int, password: str) -> None:
    salt = secrets.token_bytes(16)
    db.execute(
        "UPDATE admin_users SET password_salt = ?, password_hash = ? WHERE id = ?",
        (salt, hash_password(password, salt), user_id),
    )


def create_session(user_id: int) -> tuple[str, str]:
    """Create a session row. Returns (cookie token, csrf token)."""
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    expires = (datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS)).isoformat()
    db.execute("DELETE FROM auth_sessions WHERE expires_at < ?", (_now(),))
    db.execute(
        "INSERT INTO auth_sessions (user_id, token_hash, expires_at, csrf_token) VALUES (?, ?, ?, ?)",
        (user_id, hash_token(token), expires, csrf),
    )
    return token, csrf


def delete_session(token: str) -> None:
    if token:
        db.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (hash_token(token),))


def delete_other_sessions(user_id: int, keep_token: str) -> None:
    db.execute(
        "DELETE FROM auth_sessions WHERE user_id = ? AND token_hash != ?",
        (user_id, hash_token(keep_token or "")),
    )


def get_session(request: Request) -> Optional[dict[str, Any]]:
    """The signed-in session for this request, or None."""
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    rows = db.query(
        "SELECT s.user_id, s.csrf_token, s.expires_at, u.username "
        "FROM auth_sessions s JOIN admin_users u ON u.id = s.user_id "
        "WHERE s.token_hash = ?",
        (hash_token(token),),
    )
    if not rows or rows[0]["expires_at"] < _now():
        return None
    return rows[0]


def require_auth_no_csrf(request: Request) -> dict[str, Any]:
    session = get_session(request)
    if session is None:
        raise HTTPException(status_code=401, detail="Sign in to use this page.")
    return session


def require_auth(request: Request) -> dict[str, Any]:
    """FastAPI dependency: signed-in admin, plus the CSRF token on writes."""
    session = require_auth_no_csrf(request)
    if request.method not in SAFE_METHODS:
        sent = request.headers.get(CSRF_HEADER, "")
        if not sent or not hmac.compare_digest(sent, session["csrf_token"]):
            raise HTTPException(
                status_code=403,
                detail="This request is missing its security token. Reload the page and try again.",
            )
    return session


def set_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_HOURS * 3600,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
        path="/",
    )


def clear_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")
