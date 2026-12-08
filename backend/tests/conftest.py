"""Shared test fixtures for Harbor Net.

Every test runs against a fresh, empty temp SQLite DB, with live probing off,
no SSH/SNMP secrets in the environment and no inventory file resolvable.
Nothing here reads or writes data/harbor.db or the real config/ inventories.
"""
import json
import os
import pathlib
import socket
import sqlite3
import traceback

import pytest

# Set before app.main (and the poller module) is imported anywhere.
os.environ["HARBOR_POLLER_DISABLED"] = "1"

import app.db  # noqa: E402
import app.inventory  # noqa: E402

NET_FAMILIES = {int(socket.AF_INET), int(socket.AF_INET6)}

DEFAULT_COMMAND = "interface Gi1/0/14 ; power inline never"
DEFAULT_ROLLBACK = "interface Gi1/0/14 ; power inline auto"
DEFAULT_DEVICE = "sw-test-01"


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Temp DB + clean env + no inventory, for every test."""
    monkeypatch.setattr(app.db, "DB_PATH", pathlib.Path(tmp_path) / "t.db")
    app.db.init_db()

    monkeypatch.setenv("HARBOR_POLLER_DISABLED", "1")
    monkeypatch.delenv("HARBOR_LIVE", raising=False)
    for name in list(os.environ):
        if name.startswith("HARBOR_SSH_") or name.startswith("HARBOR_SNMP_"):
            monkeypatch.delenv(name, raising=False)

    missing_dir = pathlib.Path(tmp_path) / "no-config"
    monkeypatch.setenv("HARBOR_INVENTORY", str(missing_dir / "inventory.yml"))
    monkeypatch.setattr(app.inventory, "LOCAL_FILE", missing_dir / "inventory.local.yml")
    monkeypatch.setattr(app.inventory, "SHARED_FILE", missing_dir / "inventory.shared.yml")
    yield tmp_path


@pytest.fixture
def db_path():
    return str(app.db.DB_PATH)


def _q(sql, params=()):
    con = sqlite3.connect(str(app.db.DB_PATH))
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def _exec(sql, params=()):
    con = sqlite3.connect(str(app.db.DB_PATH))
    try:
        cur = con.execute(sql, params)
        con.commit()
        return cur.lastrowid
    finally:
        con.close()


@pytest.fixture
def db_query():
    """db_query(sql, params=()) -> list of tuples from the temp DB."""
    return _q


@pytest.fixture
def anon_client():
    """Unauthenticated TestClient without startup hooks or poller."""
    from fastapi.testclient import TestClient

    import app.main

    return TestClient(app.main.app)


@pytest.fixture
def client(anon_client):
    """Signed-in TestClient with session cookie and X-CSRF-Token header."""
    r = anon_client.post(
        "/api/auth/setup",
        json={"username": "test-admin", "password": "test password 12345"},
    )
    assert r.status_code == 200, f"test admin setup failed: {r.status_code} {r.text}"
    anon_client.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return anon_client


@pytest.fixture
def write_inventory(tmp_path, monkeypatch):
    """write_inventory(devices, defaults=None) -> Path; sets HARBOR_INVENTORY."""
    import yaml

    def _write(devices, defaults=None):
        path = pathlib.Path(tmp_path) / "inventory.test.yml"
        doc = {"version": 1, "defaults": defaults or {"timeout": 1.0}, "devices": list(devices)}
        path.write_text(yaml.safe_dump(doc, sort_keys=False))
        monkeypatch.setenv("HARBOR_INVENTORY", str(path))
        return path

    return _write


@pytest.fixture
def insert_approval():
    """insert_approval(**overrides) -> id of a new approvals row."""

    def _insert(**overrides):
        row = {
            "title": "Turn off PoE on Gi1/0/14",
            "target_device": DEFAULT_DEVICE,
            "status": "waiting",
            "proposed_at": "2026-11-26T20:00:00+00:00",
            "command": DEFAULT_COMMAND,
            "rollback_json": json.dumps(DEFAULT_ROLLBACK),
        }
        row.update(overrides)
        cols = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        return _exec("INSERT INTO approvals (%s) VALUES (%s)" % (cols, marks), tuple(row.values()))

    return _insert


@pytest.fixture
def insert_voucher():
    """insert_voucher(**overrides) -> code of a new vouchers row."""

    def _insert(**overrides):
        row = {
            "code": "1234-5678",
            "site": "main-campus",
            "vlan_id": 30,
            "duration_minutes": 60,
            "device_limit": 1,
            "created_at": "2026-11-26T20:00:00+00:00",
            "expires_at": "2099-01-01T00:00:00+00:00",
            "status": "active",
        }
        row.update(overrides)
        cols = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        _exec("INSERT INTO vouchers (%s) VALUES (%s)" % (cols, marks), tuple(row.values()))
        return row["code"]

    return _insert


@pytest.fixture
def table_counts():
    """table_counts() -> {table: row count} for every user table."""

    def _counts():
        tabs = [
            r[0]
            for r in _q(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        return {t: _q("SELECT COUNT(*) FROM %s" % t)[0][0] for t in tabs}

    return _counts


class SocketTripwire:
    """Record every socket-ish call, tagged with address family."""

    def __init__(self):
        self.events = []
        self._phase = "setup"

    def phase(self, name):
        self._phase = name

    def record(self, kind, family=None):
        self.events.append(
            {
                "phase": self._phase,
                "kind": kind,
                "family": None if family is None else int(family),
                "stack": "".join(traceback.format_stack(limit=12)),
            }
        )

    def net_events(self, phase=None):
        out = []
        for e in self.events:
            if phase is not None and e["phase"] != phase:
                continue
            if e["family"] is None or e["family"] in NET_FAMILIES:
                out.append(e)
        return out

    def unix_events(self, phase=None):
        return [
            e
            for e in self.events
            if (phase is None or e["phase"] == phase)
            and e["family"] is not None
            and e["family"] not in NET_FAMILIES
        ]


@pytest.fixture
def tripwire(monkeypatch):
    """Patch socket construction, connection and lookup entry points."""
    tw = SocketTripwire()

    real_init = socket.socket.__init__

    def fake_init(self, family=socket.AF_INET, *args, **kwargs):
        tw.record("socket.__init__", family)
        return real_init(self, family, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "__init__", fake_init)

    for meth in ("connect", "connect_ex", "send", "sendall", "sendto"):
        real = getattr(socket.socket, meth)

        def make(name, real_fn):
            def wrapper(self, *args, **kwargs):
                tw.record(name, getattr(self, "family", None))
                return real_fn(self, *args, **kwargs)

            return wrapper

        monkeypatch.setattr(socket.socket, meth, make(meth, real))

    real_create = socket.create_connection

    def fake_create(address, *args, **kwargs):
        tw.record("create_connection", socket.AF_INET)
        return real_create(address, *args, **kwargs)

    monkeypatch.setattr(socket, "create_connection", fake_create)

    real_gai = socket.getaddrinfo

    def fake_gai(*args, **kwargs):
        tw.record("getaddrinfo", socket.AF_INET)
        return real_gai(*args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", fake_gai)

    return tw
