import json
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db import execute, query
from app.errors import NEEDS_CONNECTION, action_blocked
from app.models import Message, ToolResult
from app.services import agent_settings, ollama_chat, tools

router = APIRouter(prefix="/api", tags=["agent"])


class MessageIn(BaseModel):
    body: str = ""


class AgentSettingsIn(BaseModel):
    model: Optional[str] = None
    temperature: Optional[float] = None
    num_ctx: Optional[int] = None
    system_prompt: Optional[str] = None


class PingSweepIn(BaseModel):
    group: Optional[str] = None
    site: Optional[str] = None


class PortStatusIn(BaseModel):
    device: str
    port: Optional[str] = None


def _parse(payload_json: Optional[str]) -> Any:
    if payload_json is None:
        return None
    try:
        return json.loads(payload_json)
    except (TypeError, ValueError):
        return payload_json


def _tool_row(row: dict) -> dict:
    return {
        "id": row["id"],
        "message_id": row["message_id"],
        "tool_name": row["tool_name"],
        "ran_at": row["ran_at"],
        "payload": _parse(row["payload_json"]),
    }


def _tool_results_for(message_id: int) -> list[dict]:
    rows = query(
        "SELECT * FROM tool_results WHERE message_id = ? ORDER BY id", (message_id,)
    )
    return [_tool_row(r) for r in rows]


def _message_row(row: dict) -> dict:
    out = dict(row)
    out["tool_results"] = _tool_results_for(row["id"])
    return out


@router.get("/messages", response_model=list[Message])
def list_messages(limit: int = 50):
    rows = query(
        "SELECT * FROM messages ORDER BY created_at ASC, id ASC LIMIT ?", (limit,)
    )
    return [_message_row(r) for r in rows]


@router.get("/agent/models")
def agent_models():
    """Installed Ollama models, plus which one the console is set to use."""
    status = ollama_chat.ping()
    models: list[dict] = []
    if status["reachable"]:
        try:
            models = ollama_chat.list_models()
        except ollama_chat.OllamaUnavailable as exc:
            status = {**status, "reachable": False, "error": str(exc)}
    settings = agent_settings.get_all()
    return {
        "reachable": status["reachable"],
        "url": status["url"],
        "error": status["error"],
        "model_count": len(models),
        "models": models,
        "selected": settings["model"],
    }


@router.get("/agent/settings")
def agent_settings_get():
    return agent_settings.get_all()


@router.put("/agent/settings")
def agent_settings_put(body: AgentSettingsIn):
    values = {k: v for k, v in body.model_dump().items() if v is not None}
    if "model" in values and values["model"]:
        try:
            installed = {m["name"] for m in ollama_chat.list_models()}
        except ollama_chat.OllamaUnavailable as exc:
            raise HTTPException(
                status_code=409,
                detail=f"Cannot reach Ollama to confirm that model: {exc}",
            ) from exc
        if values["model"] not in installed:
            raise HTTPException(
                status_code=400,
                detail=f"{values['model']} is not installed on this Ollama server.",
            )
    return agent_settings.set_many(values)


@router.post("/messages")
def post_message(body: Optional[MessageIn] = None):
    """Store the message, ask the selected Ollama model, store its reply."""
    text = (body.body if body else "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="The message is empty.")

    settings = agent_settings.get_all()
    model = settings["model"]
    if not model:
        raise action_blocked(
            NEEDS_CONNECTION,
            "agent_chat",
            "No agent model is connected to this console, so no reply can be generated.",
            "Open Agent model in the console and pick one of your local Ollama models.",
        )

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    execute(
        "INSERT INTO messages (author, body, title, created_at) VALUES (?, ?, ?, ?)",
        ("user", text, None, now),
    )
    user_id = query("SELECT MAX(id) AS id FROM messages")[0]["id"]

    history = query(
        "SELECT author, body FROM messages ORDER BY id DESC LIMIT 20"
    )
    history.reverse()
    chat_messages = [{"role": "system", "content": settings["system_prompt"]}]
    for row in history:
        role = "assistant" if row["author"] == "agent" else "user"
        chat_messages.append({"role": role, "content": row["body"]})

    try:
        reply = ollama_chat.chat(
            model,
            chat_messages,
            temperature=settings["temperature"],
            num_ctx=settings["num_ctx"],
        )
    except ollama_chat.OllamaUnavailable as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    reply_now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    execute(
        "INSERT INTO messages (author, body, title, created_at) VALUES (?, ?, ?, ?)",
        ("agent", reply, model, reply_now),
    )
    agent_id = query("SELECT MAX(id) AS id FROM messages")[0]["id"]

    rows = query("SELECT * FROM messages WHERE id IN (?, ?) ORDER BY id", (user_id, agent_id))
    return {"model": model, "messages": [_message_row(r) for r in rows]}


@router.post("/tools/ping_sweep")
def tool_ping_sweep(body: Optional[PingSweepIn] = None):
    """Real ICMP ping of every inventory device (optionally by group/site)."""
    body = body or PingSweepIn()
    return tools.ping_sweep(group=body.group, site=body.site)


@router.post("/tools/switch_port_status")
def tool_switch_port_status(body: PortStatusIn):
    """Read-only port state of an inventory switch over SNMP or SSH."""
    return tools.switch_port_status(body.device, body.port)


@router.get("/tool_results", response_model=list[ToolResult])
def list_tool_results(limit: int = 50):
    rows = query(
        "SELECT * FROM tool_results ORDER BY ran_at DESC, id DESC LIMIT ?", (limit,)
    )
    return [_tool_row(r) for r in rows]
