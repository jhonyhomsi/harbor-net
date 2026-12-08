"""Talk to a local Ollama server. Read-only with respect to network devices."""
from __future__ import annotations

import json
import os
from typing import Any, Optional

import httpx

DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_TIMEOUT = 120.0


def base_url() -> str:
    return (os.environ.get("HARBOR_OLLAMA_URL") or DEFAULT_URL).rstrip("/")


class OllamaUnavailable(RuntimeError):
    """Ollama could not be reached or returned an error."""


def _client(timeout: float) -> httpx.Client:
    return httpx.Client(timeout=timeout)


def list_models(timeout: float = 10.0) -> list[dict[str, Any]]:
    """Return installed models, newest first. Raises OllamaUnavailable."""
    url = base_url() + "/api/tags"
    try:
        with _client(timeout) as c:
            r = c.get(url)
            r.raise_for_status()
            data = r.json()
    except Exception as exc:
        raise OllamaUnavailable(f"cannot reach Ollama at {base_url()}: {exc}") from exc

    out: list[dict[str, Any]] = []
    for m in data.get("models", []) or []:
        name = m.get("name") or m.get("model")
        if not name:
            continue
        details = m.get("details") or {}
        out.append({
            "name": name,
            "size": m.get("size"),
            "modified_at": m.get("modified_at"),
            "parameter_size": details.get("parameter_size"),
            "family": details.get("family"),
        })
    out.sort(key=lambda m: str(m.get("modified_at") or ""), reverse=True)
    return out


def ping() -> dict[str, Any]:
    """Cheap reachability check used by the UI."""
    try:
        models = list_models(timeout=6.0)
    except OllamaUnavailable as exc:
        return {"reachable": False, "url": base_url(), "model_count": 0, "error": str(exc)}
    return {"reachable": True, "url": base_url(), "model_count": len(models), "error": None}


def chat(model: str,
         messages: list[dict[str, str]],
         temperature: float = 0.3,
         num_ctx: Optional[int] = None,
         timeout: float = DEFAULT_TIMEOUT) -> str:
    """Send a non-streaming chat request and return the reply text."""
    if not model:
        raise OllamaUnavailable("no model selected")
    options: dict[str, Any] = {"temperature": float(temperature)}
    if num_ctx:
        options["num_ctx"] = int(num_ctx)
    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        "options": options,
    }
    url = base_url() + "/api/chat"
    try:
        with _client(timeout) as c:
            r = c.post(url, json=payload)
            if r.status_code >= 400:
                raise OllamaUnavailable(
                    f"Ollama returned {r.status_code}: {r.text[:300]}"
                )
            data = r.json()
    except OllamaUnavailable:
        raise
    except Exception as exc:
        raise OllamaUnavailable(f"chat request to Ollama failed: {exc}") from exc

    msg = data.get("message") or {}
    content = (msg.get("content") or "").strip()
    if not content:
        raise OllamaUnavailable("Ollama returned an empty reply")
    return content
