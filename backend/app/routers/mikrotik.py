"""MikroTik directory API: saved routers and RouterOS management over REST.

Every route needs a signed-in admin. Every change also needs the CSRF token
and an explicit confirm flag, and is written to the audit table.
"""
import asyncio
import re
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app import auth
from app.services import mikrotik_sections as sections
from app.services import mikrotik_store as store
from app.services import routeros

router = APIRouter(prefix="/api/mikrotik", tags=["mikrotik"], dependencies=[Depends(auth.require_auth)])

SECRET_RE = re.compile(r"password|passphrase|private-key|preshared-key|pre-shared-key|secret", re.I)
FIELD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,63}$")
ITEM_RE = re.compile(r"^\*[0-9A-Fa-f]{1,8}$")
HIDDEN = "(hidden)"
MAX_ROWS = 1000
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
STATUS = {"timeout": 504, "path": 422, "method": 405}


class RouterIn(BaseModel):
    name: str
    host: str
    port: Optional[int] = None
    use_tls: bool = True
    verify_tls: bool = True
    username: str
    password: str
    timeout: float = 8
    transport: str = "rest"
    ca_bundle: Optional[str] = None


class RouterPatch(BaseModel):
    name: Optional[str] = None
    host: Optional[str] = None
    port: Optional[int] = None
    use_tls: Optional[bool] = None
    verify_tls: Optional[bool] = None
    username: Optional[str] = None
    password: Optional[str] = None
    timeout: Optional[float] = None
    transport: Optional[str] = None
    ca_bundle: Optional[str] = None


class Change(BaseModel):
    values: dict[str, Any] = {}
    confirm: bool = False


class Command(BaseModel):
    method: str = "GET"
    path: str
    body: Optional[dict[str, Any]] = None
    confirm: bool = False


def _fail(exc: routeros.RouterOSError) -> HTTPException:
    return HTTPException(
        status_code=STATUS.get(exc.kind, 502),
        detail={"code": "router_error", "kind": exc.kind, "message": exc.message},
    )


def _conn(router_id: int) -> dict:
    try:
        conn = store.secret(router_id)
    except store.StoreError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    if conn is None:
        raise HTTPException(status_code=404, detail="This router is not saved here.")
    return conn


def _section(key: str, flag: str = "") -> dict:
    section = sections.BY_KEY.get(key)
    if section is None:
        raise HTTPException(status_code=404, detail="Unknown RouterOS menu.")
    if flag and not section[flag]:
        raise HTTPException(status_code=405, detail="This menu does not allow that action from here.")
    return section


def _item(item: str) -> str:
    if not ITEM_RE.match(item):
        raise HTTPException(status_code=422, detail="That is not a valid RouterOS row id.")
    return item


def _confirmed(confirm: bool) -> None:
    if not confirm:
        raise HTTPException(status_code=400, detail="Confirm the change before it is sent to the router.")


def _redact(value: Any) -> Any:
    if isinstance(value, list):
        return [_redact(v) for v in value]
    if isinstance(value, dict):
        return {k: HIDDEN if SECRET_RE.search(str(k)) and v not in ("", None) else _redact(v) for k, v in value.items()}
    return value


def _values(raw: Optional[dict]) -> dict[str, str]:
    values: dict[str, str] = {}
    for key, value in (raw or {}).items():
        if not FIELD_RE.match(str(key)):
            raise HTTPException(status_code=422, detail=f"'{key}' is not a valid RouterOS field name.")
        if value == HIDDEN:
            continue
        if isinstance(value, bool):
            value = "true" if value else "false"
        if not isinstance(value, (str, int, float)):
            raise HTTPException(status_code=422, detail=f"The value of '{key}' must be text or a number.")
        values[str(key)] = str(value)
    return values


def _summary(values: Optional[dict]) -> str:
    return ", ".join(f"{k}={HIDDEN if SECRET_RE.search(k) else v}" for k, v in (values or {}).items())


def _rows(data: Any) -> list:
    if isinstance(data, list):
        return data
    return [data] if isinstance(data, dict) else []


async def _read(conn: dict, path: str) -> Any:
    try:
        return await routeros.call(conn, "GET", path)
    except routeros.RouterOSError as exc:
        raise _fail(exc) from None


async def _write(session: dict, conn: dict, method: str, path: str, body: Optional[dict]) -> Any:
    try:
        result = await routeros.call(conn, method, path, body)
    except routeros.RouterOSError as exc:
        store.audit(session["username"], conn, method, path, _summary(body), False, exc.message)
        raise _fail(exc) from None
    store.audit(session["username"], conn, method, path, _summary(body), True)
    return {"ok": True, "result": _redact(result)}


@router.get("/sections")
async def list_sections() -> dict:
    return {"sections": sections.SECTIONS, "layers": sections.LAYERS}


@router.get("/routers")
async def list_routers() -> list[dict]:
    return store.list_routers()


@router.post("/routers")
async def add_router(body: RouterIn) -> dict:
    try:
        return store.create(body.model_dump())
    except store.StoreError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.get("/routers/{router_id}")
async def get_router(router_id: int) -> dict:
    saved = store.get(router_id)
    if saved is None:
        raise HTTPException(status_code=404, detail="This router is not saved here.")
    return saved


@router.patch("/routers/{router_id}")
async def edit_router(router_id: int, body: RouterPatch) -> dict:
    try:
        saved = store.update(router_id, body.model_dump(exclude_none=True))
    except store.StoreError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if saved is None:
        raise HTTPException(status_code=404, detail="This router is not saved here.")
    return saved


@router.delete("/routers/{router_id}")
async def remove_router(router_id: int) -> dict:
    if not store.delete(router_id):
        raise HTTPException(status_code=404, detail="This router is not saved here.")
    return {"ok": True}


@router.post("/routers/{router_id}/test")
async def test_router(router_id: int) -> dict:
    conn = _conn(router_id)
    try:
        info = await routeros.identify(conn)
    except routeros.RouterOSError as exc:
        store.record_test(router_id, False, exc.message)
        return {"ok": False, "kind": exc.kind, "message": exc.message}
    store.record_test(router_id, True, identity=info["identity"], version=info["version"])
    return {"ok": True, **info}


@router.get("/routers/{router_id}/audit")
async def router_audit(router_id: int) -> list[dict]:
    return store.list_audit(router_id)


@router.get("/routers/{router_id}/section/{key}")
async def read_section(router_id: int, key: str) -> dict:
    section = _section(key)
    rows = _rows(await _read(_conn(router_id), section["path"]))
    return {"section": section, "total": len(rows), "rows": _redact(rows[-MAX_ROWS:])}


@router.post("/routers/{router_id}/section/{key}")
async def add_row(router_id: int, key: str, body: Change, session: dict = Depends(auth.require_auth)) -> dict:
    section = _section(key, "add")
    values = _values(body.values)
    if not values:
        raise HTTPException(status_code=422, detail="Fill in at least one field.")
    _confirmed(body.confirm)
    return await _write(session, _conn(router_id), "PUT", section["path"], values)


@router.patch("/routers/{router_id}/section/{key}")
async def set_single(router_id: int, key: str, body: Change, session: dict = Depends(auth.require_auth)) -> dict:
    section = _section(key, "edit")
    if not section["single"]:
        raise HTTPException(status_code=422, detail="Choose the row to change.")
    values = _values(body.values)
    if not values:
        raise HTTPException(status_code=422, detail="Nothing was changed.")
    _confirmed(body.confirm)
    return await _write(session, _conn(router_id), "POST", section["path"] + "/set", values)


@router.patch("/routers/{router_id}/section/{key}/{item}")
async def set_row(router_id: int, key: str, item: str, body: Change, session: dict = Depends(auth.require_auth)) -> dict:
    section = _section(key, "edit")
    values = _values(body.values)
    if not values:
        raise HTTPException(status_code=422, detail="Nothing was changed.")
    _confirmed(body.confirm)
    return await _write(session, _conn(router_id), "PATCH", f"{section['path']}/{_item(item)}", values)


@router.delete("/routers/{router_id}/section/{key}/{item}")
async def remove_row(
    router_id: int, key: str, item: str, confirm: bool = False, session: dict = Depends(auth.require_auth)
) -> dict:
    section = _section(key, "remove")
    _confirmed(confirm)
    return await _write(session, _conn(router_id), "DELETE", f"{section['path']}/{_item(item)}", None)


@router.post("/routers/{router_id}/section/{key}/{item}/{action}")
async def toggle_row(
    router_id: int, key: str, item: str, action: str, body: Change, session: dict = Depends(auth.require_auth)
) -> dict:
    section = _section(key, "toggle")
    if action not in ("enable", "disable"):
        raise HTTPException(status_code=404, detail="Unknown action.")
    _confirmed(body.confirm)
    values = {"disabled": "true" if action == "disable" else "false"}
    return await _write(session, _conn(router_id), "PATCH", f"{section['path']}/{_item(item)}", values)


@router.post("/routers/{router_id}/command")
async def run_command(router_id: int, body: Command, session: dict = Depends(auth.require_auth)) -> dict:
    """Free-form RouterOS REST request.

    This endpoint is closed. Every free-form call — every write, every GET, and
    every allowlisted read on a native-api router — is refused here, before a
    socket opens. Reading a section goes through the table endpoints above.
    """
    raise HTTPException(status_code=405, detail="The free-form command box is disabled. Use a menu above.")


@router.get("/routers/{router_id}/osi")
async def osi_view(router_id: int) -> dict:
    """What the router reports right now, grouped by OSI layer."""
    conn = _conn(router_id)
    await _read(conn, "system/identity")
    gate = asyncio.Semaphore(4)

    async def one(section: dict) -> dict:
        item = {"key": section["key"], "title": section["title"], "path": section["path"], "layer": section["layer"]}
        async with gate:
            try:
                rows = _rows(await routeros.call(conn, "GET", section["path"]))
            except routeros.RouterOSError as exc:
                return {**item, "available": False, "kind": exc.kind, "message": exc.message}
        return {**item, "available": True, "count": len(rows), "sample": _redact(rows[:5])}

    picked = [s for s in sections.SECTIONS if s["osi"]]
    results = await asyncio.gather(*(one(s) for s in picked))
    layers = [dict(layer, items=[r for r in results if r["layer"] == layer["layer"]]) for layer in sections.LAYERS]
    return {"source": "RouterOS REST API, read just now", "layers": layers}
