"""Persisted agent settings (which Ollama model the console chats with)."""
from __future__ import annotations

from typing import Any, Optional

from app.db import execute, query

DEFAULTS: dict[str, Any] = {
    "model": "",
    "temperature": 0.3,
    "num_ctx": 8192,
    "system_prompt": (
        "You are the Harbor Net assistant for a school network console. "
        "You help the administrator understand their network. "
        "You can never change a device: this console is read-only. "
        "If you are unsure, say so instead of guessing."
    ),
}

_NUMERIC = {"temperature": float, "num_ctx": int}


def _ensure_table() -> None:
    execute(
        "CREATE TABLE IF NOT EXISTS agent_settings ("
        "key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )


def get_all() -> dict[str, Any]:
    _ensure_table()
    rows = query("SELECT key, value FROM agent_settings")
    stored = {r["key"]: r["value"] for r in rows}
    out: dict[str, Any] = {}
    for key, default in DEFAULTS.items():
        raw = stored.get(key)
        if raw is None:
            out[key] = default
            continue
        caster = _NUMERIC.get(key)
        if caster is None:
            out[key] = raw
            continue
        try:
            out[key] = caster(raw)
        except (TypeError, ValueError):
            out[key] = default
    return out


def get(key: str) -> Any:
    return get_all().get(key)


def set_many(values: dict[str, Any]) -> dict[str, Any]:
    _ensure_table()
    for key, value in values.items():
        if key not in DEFAULTS:
            continue
        if value is None:
            continue
        execute(
            "INSERT INTO agent_settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )
    return get_all()
