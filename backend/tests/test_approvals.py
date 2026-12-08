"""Approval state machine; apply is read-only and never reaches a device."""
import json

import pytest

import app.drivers.resolver as resolver
from app.drivers import REGISTRY
from app.drivers.base import ReadOnlyDriver

from tests.conftest import DEFAULT_COMMAND, DEFAULT_DEVICE, DEFAULT_ROLLBACK, _q

NOT_APPROVED_MSG = "cannot apply: status is waiting, must be approved"


def _status(aid):
    return _q("SELECT status FROM approvals WHERE id = ?", (aid,))[0][0]


def test_approve_waiting(client, insert_approval):
    aid = insert_approval()
    r = client.post("/api/approvals/%d/approve" % aid)
    assert r.status_code == 200, r.text
    assert _status(aid) == "approved"


def test_reject_waiting(client, insert_approval):
    aid = insert_approval()
    r = client.post("/api/approvals/%d/reject" % aid)
    assert r.status_code == 200, r.text
    assert _status(aid) == "rejected"


def test_approve_twice_is_409_plain_string(client, insert_approval):
    aid = insert_approval()
    assert client.post("/api/approvals/%d/approve" % aid).status_code == 200
    r = client.post("/api/approvals/%d/approve" % aid)
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert isinstance(detail, str) and detail.strip()
    assert _status(aid) == "approved"


@pytest.mark.parametrize("action", ["approve", "reject", "apply"])
def test_unknown_id_is_404(client, action):
    r = client.post("/api/approvals/999999/%s" % action)
    assert r.status_code == 404


def test_apply_while_waiting_is_409(client, insert_approval, table_counts):
    aid = insert_approval()
    before = table_counts()
    r = client.post("/api/approvals/%d/apply" % aid)
    assert r.status_code == 409
    assert r.json()["detail"] == NOT_APPROVED_MSG
    assert _status(aid) == "waiting"
    assert table_counts() == before


def _approved(client, insert_approval):
    aid = insert_approval()
    assert client.post("/api/approvals/%d/approve" % aid).status_code == 200
    return aid


def _assert_read_only(r, aid):
    assert r.status_code == 409, r.text
    assert "not implemented" not in r.text.lower()
    d = r.json()["detail"]
    assert isinstance(d, dict), d
    assert d["code"] == "read_only"
    assert d["feature"] == "apply"
    assert d["approval_id"] == aid
    assert d["device"] == DEFAULT_DEVICE
    assert d["command"] == DEFAULT_COMMAND
    assert d["rollback"] in (DEFAULT_ROLLBACK, json.dumps(DEFAULT_ROLLBACK)), d["rollback"]
    assert d["message"].strip() and d["next_step"].strip()
    return d


def test_apply_approved_is_read_only_409(client, insert_approval):
    aid = _approved(client, insert_approval)
    d = _assert_read_only(client.post("/api/approvals/%d/apply" % aid), aid)
    assert d["rollback"] == DEFAULT_ROLLBACK


def test_apply_changes_nothing(client, insert_approval, table_counts):
    aid = _approved(client, insert_approval)
    before = table_counts()
    _assert_read_only(client.post("/api/approvals/%d/apply" % aid), aid)
    assert _status(aid) == "approved"
    assert _q("SELECT COUNT(*) FROM approvals WHERE status = 'applied'")[0][0] == 0
    assert table_counts() == before


def test_apply_opens_no_network_socket(client, insert_approval, tripwire):
    aid = _approved(client, insert_approval)
    tripwire.phase("apply")
    _assert_read_only(client.post("/api/approvals/%d/apply" % aid), aid)
    assert tripwire.net_events("apply") == [], [e["kind"] for e in tripwire.net_events("apply")]


def test_tripwire_positive_control(tripwire):
    import socket

    tripwire.phase("control")
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.close()
    assert tripwire.net_events("control")


DRIVER_ENTRY_POINTS = ("probe", "read", "run_show", "_ping_once", "_get", "_walk", "snmp_get", "snmp_walk")
RESOLVER_ENTRY_POINTS = ("probe_device", "probe_all", "_probe_entry", "driver_for", "_build_driver")


def test_apply_calls_no_driver_or_resolver(client, insert_approval, monkeypatch):
    aid = _approved(client, insert_approval)
    patched = []

    def boom(*a, **k):
        raise AssertionError("apply must not reach a driver")

    classes = set(REGISTRY.values()) | {ReadOnlyDriver}
    for cls in classes:
        for name in DRIVER_ENTRY_POINTS:
            if name in vars(cls):
                monkeypatch.setattr(cls, name, boom)
                patched.append("%s.%s" % (cls.__name__, name))
    for name in RESOLVER_ENTRY_POINTS:
        if hasattr(resolver, name):
            monkeypatch.setattr(resolver, name, boom)
            patched.append("resolver.%s" % name)
    assert any(p.startswith("resolver.probe_device") for p in patched)
    assert len(patched) >= 8, patched
    _assert_read_only(client.post("/api/approvals/%d/apply" % aid), aid)
