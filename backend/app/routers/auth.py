"""Sign-in endpoints for the Harbor Net management pages."""
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from app import auth

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Kept so other routers can import the dependencies from here as well.
require_auth = auth.require_auth
require_auth_no_csrf = auth.require_auth_no_csrf

MAX_FAILS = 5
LOCK_SECONDS = 300
_FAILS: dict[str, list[float]] = {}


class Credentials(BaseModel):
    username: str
    password: str


class PasswordChange(BaseModel):
    current_password: str
    new_password: str


def _fail_key(request: Request, username: str) -> str:
    host = request.client.host if request.client else "?"
    return f"{host}|{username.strip().lower()}"


def _check_lock(key: str) -> None:
    now = time.monotonic()
    recent = [t for t in _FAILS.get(key, []) if now - t < LOCK_SECONDS]
    if recent:
        _FAILS[key] = recent
    else:
        _FAILS.pop(key, None)
    if len(recent) >= MAX_FAILS:
        raise HTTPException(
            status_code=429,
            detail="Too many failed sign-in attempts. Wait a few minutes and try again.",
        )


@router.get("/session")
async def session_info(request: Request) -> dict[str, Any]:
    session = auth.get_session(request)
    if session is None:
        return {"authenticated": False, "setup_needed": auth.admin_count() == 0}
    return {
        "authenticated": True,
        "setup_needed": False,
        "username": session["username"],
        "csrf_token": session["csrf_token"],
    }


@router.post("/setup")
async def first_admin(body: Credentials, request: Request, response: Response) -> dict[str, Any]:
    """Create the first admin account. Refused once any admin exists."""
    if auth.admin_count() > 0:
        raise HTTPException(status_code=409, detail="An admin account already exists. Sign in instead.")
    username = auth.check_username(body.username)
    password = auth.check_new_password(body.password)
    user_id = auth.create_admin(username, password)
    token, csrf = auth.create_session(user_id)
    auth.set_cookie(response, request, token)
    return {"username": username, "csrf_token": csrf}


@router.post("/login")
async def login(body: Credentials, request: Request, response: Response) -> dict[str, Any]:
    username = body.username.strip()
    key = _fail_key(request, username)
    _check_lock(key)
    user_id = auth.authenticate(username, body.password)
    if user_id is None:
        _FAILS.setdefault(key, []).append(time.monotonic())
        raise HTTPException(status_code=401, detail="Wrong username or password.")
    _FAILS.pop(key, None)
    token, csrf = auth.create_session(user_id)
    auth.set_cookie(response, request, token)
    return {"username": username, "csrf_token": csrf}


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    session: dict[str, Any] = Depends(auth.require_auth),
) -> dict[str, Any]:
    auth.delete_session(request.cookies.get(auth.COOKIE_NAME, ""))
    auth.clear_cookie(response)
    return {"ok": True}


@router.post("/password")
async def change_password(
    body: PasswordChange,
    request: Request,
    session: dict[str, Any] = Depends(auth.require_auth),
) -> dict[str, Any]:
    if auth.authenticate(session["username"], body.current_password) is None:
        raise HTTPException(status_code=403, detail="The current password is wrong.")
    auth.set_password(session["user_id"], auth.check_new_password(body.new_password))
    auth.delete_other_sessions(session["user_id"], request.cookies.get(auth.COOKIE_NAME, ""))
    return {"ok": True}
