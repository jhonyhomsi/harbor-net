"""Guest voucher listing over the vouchers table.

Vouchers are issued and revoked by the Wi-Fi controller, and this build has no
controller connector. Listing reads the table; create and revoke answer with a
prompt explaining that, and never generate a code or change a stored row.
"""
from datetime import datetime, timezone

from app.db import query


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _with_expired(row: dict, now_iso: str) -> dict:
    out = dict(row)
    out["expired"] = bool(out.get("expires_at")) and out["expires_at"] < now_iso
    return out


def list_vouchers(status: str | None = None) -> list[dict]:
    if status:
        rows = query("SELECT * FROM vouchers WHERE status = ? ORDER BY created_at DESC, id DESC",
                     (status,))
    else:
        rows = query("SELECT * FROM vouchers ORDER BY created_at DESC, id DESC")
    now_iso = _now().isoformat()
    return [_with_expired(r, now_iso) for r in rows]


def get_voucher(code: str) -> dict | None:
    rows = query("SELECT * FROM vouchers WHERE code = ?", (code,))
    return _with_expired(rows[0], _now().isoformat()) if rows else None
