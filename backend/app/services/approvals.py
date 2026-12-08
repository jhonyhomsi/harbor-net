"""Approval state machine over the approvals and activity tables.

Approve and reject are local decisions: they move a request from waiting to
approved or rejected and log one activity row. This console never writes to a
device, so an approved change is never sent anywhere. Apply only hands back
the target device, the exact command and the rollback text so the operator can
run it by hand; it leaves the row approved and writes nothing.
"""
import json
from datetime import datetime, timezone

from app.db import execute, query

ALLOWED = {
    "waiting": {"approved", "rejected"},
    "approved": set(),
    "applied": set(),  # legacy rows only; nothing in this build sets it
    "rejected": set(),
    "failed": set(),
}

JSON_FIELDS = ("diff_json", "impact_json", "rollback_json", "reason_json")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _log(summary: str, changed: int = 0, kind: str = "approval") -> None:
    execute(
        "INSERT INTO activity (happened_at, summary, changed, kind) VALUES (?, ?, ?, ?)",
        (_now(), summary, changed, kind),
    )


def _parse(row: dict) -> dict:
    out = dict(row)
    for field in JSON_FIELDS:
        raw = out.get(field)
        key = field[: -len("_json")]
        out[key] = json.loads(raw) if raw else None
    return out


def get_approval(approval_id: int) -> dict | None:
    rows = query("SELECT * FROM approvals WHERE id = ?", (approval_id,))
    return _parse(rows[0]) if rows else None


def list_approvals(status: str | None = None) -> list[dict]:
    if status:
        rows = query(
            "SELECT * FROM approvals WHERE status = ? ORDER BY proposed_at DESC, id DESC",
            (status,),
        )
    else:
        rows = query("SELECT * FROM approvals ORDER BY proposed_at DESC, id DESC")
    return [_parse(r) for r in rows]


def transition(approval_id: int, new_status: str) -> dict:
    """Record a local approve/reject decision."""
    current = get_approval(approval_id)
    if current is None:
        raise ValueError("approval not found")
    old = current["status"]
    if new_status not in ALLOWED.get(old, set()):
        raise ValueError(f"cannot go from {old} to {new_status}")
    execute("UPDATE approvals SET status = ?, decided_at = ? WHERE id = ?",
            (new_status, _now(), approval_id))
    _log(f"Approval #{approval_id} '{current['title']}': {old} -> {new_status}", 0)
    return get_approval(approval_id)


def manual_apply_details(row: dict) -> dict:
    """What the operator needs to make an approved change by hand. Read-only."""
    return {
        "approval_id": row["id"],
        "device": row.get("target_device"),
        "command": row.get("command"),
        "rollback": row.get("rollback"),
    }
