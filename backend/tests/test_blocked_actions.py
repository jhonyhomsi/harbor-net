"""Actions this build cannot perform answer a structured 409, never 501."""
import sqlite3

import pytest

import app.db

CASES = [
    ("/api/messages", {"body": "hello"}, "needs_connection", "agent_chat"),
    ("/api/vouchers", {"count": 1, "duration_minutes": 60, "device_limit": 1}, "needs_connection", "vouchers"),
    ("/api/tools/ping_sweep", {"group": None, "site": None}, "setup_required", "ping_sweep"),
    ("/api/tools/switch_port_status", {"device": "sw-test-01"}, "setup_required", "switch_port_status"),
    ("/api/poll", {}, "setup_required", "devices"),
]
SETUP_CASES = [c for c in CASES if c[2] == "setup_required"]


def _check_blocked(r, code, feature):
    assert r.status_code == 409, (r.status_code, r.text)
    assert r.status_code != 501
    assert "not implemented" not in r.text.lower()
    detail = r.json()["detail"]
    assert isinstance(detail, dict), detail
    assert detail["code"] == code
    assert detail["feature"] == feature
    assert isinstance(detail["message"], str) and detail["message"].strip()
    assert isinstance(detail["next_step"], str) and detail["next_step"].strip()
    return detail


@pytest.mark.parametrize("path,body,code,feature", CASES, ids=[c[0] for c in CASES])
def test_blocked_action(client, table_counts, path, body, code, feature):
    before = table_counts()
    r = client.post(path, json=body)
    _check_blocked(r, code, feature)
    assert table_counts() == before


@pytest.mark.parametrize("path,body,code,feature", SETUP_CASES, ids=[c[0] for c in SETUP_CASES])
def test_setup_required_lists_missing(client, path, body, code, feature):
    r = client.post(path, json=body)
    detail = _check_blocked(r, code, feature)
    missing = detail.get("missing")
    assert isinstance(missing, list) and missing, detail
    assert all(isinstance(m, str) and m.strip() for m in missing)


def test_revoke_unknown_voucher_is_404(client):
    r = client.post("/api/vouchers/0000-0000/revoke")
    assert r.status_code == 404
    assert r.json()["detail"] == "voucher not found"


def _voucher_row(code):
    con = sqlite3.connect(str(app.db.DB_PATH))
    try:
        return con.execute("SELECT * FROM vouchers WHERE code = ?", (code,)).fetchall()
    finally:
        con.close()


def test_revoke_existing_voucher_is_blocked_and_unchanged(client, insert_voucher, table_counts):
    code = insert_voucher()
    before_row = _voucher_row(code)
    before = table_counts()
    r = client.post("/api/vouchers/%s/revoke" % code)
    _check_blocked(r, "needs_connection", "vouchers")
    assert _voucher_row(code) == before_row
    assert table_counts() == before


@pytest.mark.parametrize(
    "path,body,feature",
    [("/api/tools/ping_sweep", {}, "ping_sweep"), ("/api/poll", {}, "devices")],
)
def test_inventory_without_live_still_blocked_and_silent(
    client, write_inventory, tripwire, path, body, feature
):
    write_inventory([{"name": "lo-test", "host": "127.0.0.1", "driver": "icmp", "group": "test"}])
    tripwire.phase("call")
    r = client.post(path, json=body)
    detail = _check_blocked(r, "setup_required", feature)
    assert any("HARBOR_LIVE" in m for m in detail["missing"]), detail
    assert tripwire.net_events("call") == [], [e["kind"] for e in tripwire.net_events("call")]
