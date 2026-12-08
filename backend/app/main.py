import asyncio
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app import auth as session_auth
from app.db import init_db
from app.routers import agent, approvals, drivers, network, setup
from app.services.poller import POLL_SECONDS, POLLER_DISABLED, poller_loop

# app/main.py -> app -> backend -> school-net-console (repo root with the static UI)
BACKEND = Path(__file__).resolve().parent.parent
ROOT = BACKEND.parent


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    task = None
    if not POLLER_DISABLED:
        task = asyncio.create_task(poller_loop(POLL_SECONDS))
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(title="Harbor Net Console API", version="0.1.0", lifespan=lifespan)

# Add CORS middleware only
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_require_session = [Depends(session_auth.require_auth)]

app.include_router(network.router, dependencies=_require_session)
app.include_router(agent.router, dependencies=_require_session)
app.include_router(approvals.router, dependencies=_require_session)
app.include_router(drivers.router, dependencies=_require_session)
app.include_router(setup.router, dependencies=_require_session)
# Include authentication router
from app.routers import auth  # noqa: E402
app.include_router(auth.router)
# Include MikroTik router
from app.routers import mikrotik  # noqa: E402
app.include_router(mikrotik.router)


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "harbor-net-console"}


# --- UI serving (registered after the routers so /api always wins) ---
(BACKEND / "static").mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(BACKEND / "static")), name="static")


def _page(filename: str, media_type: str | None = None):
    path = ROOT / filename
    if not path.is_file():
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail=f"{filename} not found")
    return FileResponse(path, media_type=media_type)


def _protected_page(request: Request, filename: str, next_path: str):
    if session_auth.get_session(request) is None:
        return RedirectResponse(f"/login?next={next_path}", status_code=303)
    return _page(filename)


@app.get("/")
async def ui_index(request: Request):
    return _protected_page(request, "index.html", "/")


@app.get("/index.html")
async def ui_index_html(request: Request):
    return _protected_page(request, "index.html", "/index.html")


@app.get("/network.html")
async def ui_network(request: Request):
    return _protected_page(request, "network.html", "/network.html")


@app.get("/approval.html")
async def ui_approval(request: Request):
    return _protected_page(request, "approval.html", "/approval.html")


@app.get("/style.css")
async def ui_style():
    return _page("style.css", media_type="text/css")


@app.get("/login")
async def ui_login():
    return _page("login.html")


@app.get("/mikrotik")
async def ui_mikrotik(request: Request):
    if session_auth.get_session(request) is None:
        return RedirectResponse("/login?next=/mikrotik", status_code=303)
    return _page("mikrotik.html")


# add-device form: YAML generator (validates only, writes nothing)
from app.routers import setup_form  # noqa: E402

app.include_router(setup_form.router, dependencies=_require_session)
from app.routers import setup_connect  # noqa: E402

app.include_router(setup_connect.router, dependencies=_require_session)
