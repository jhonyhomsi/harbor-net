"""Group naming invariant: GROUPS keys must match devices.group_name values.

Device-kind GROUPS entries use the singular device-table name as both key and
match. The plural names that used to drift apart from the stored rows must not
come back, and every device-kind group must resolve to real rows.
"""
import pytest

from app import db as app_db
from app.routers import network

OLD_PLURALS = {
    "firewalls", "switches", "access_points", "servers", "lab_laptops", "remote_sites",
}
DEVICE_GROUPS = [g for g in network.GROUPS if g[2] == "device"]


def test_device_group_key_equals_match():
    assert len(DEVICE_GROUPS) == 6, f"expected 6 device groups, got {len(DEVICE_GROUPS)}"
    for key, label, kind, match in DEVICE_GROUPS:
        assert key == match, f"group {label!r}: key {key!r} != match {match!r}"


def test_no_old_plural_group_keys():
    keys = {g[0] for g in network.GROUPS}
    assert not (keys & OLD_PLURALS), f"plural keys came back: {keys & OLD_PLURALS}"


def test_overview_returns_only_known_keys_and_all_device_keys(client):
    body = client.get("/api/overview")
    assert body.status_code == 200, body.text
    returned = {g["key"] for g in body.json()["groups"]}
    known = {g[0] for g in network.GROUPS}
    device_keys = {g[0] for g in DEVICE_GROUPS}
    assert returned <= known, f"overview returned unknown keys: {returned - known}"
    assert device_keys <= returned, f"device keys missing from overview: {device_keys - returned}"


@pytest.fixture
def one_device_per_group(client, write_inventory, monkeypatch):
    """Sync one loopback inventory device into every device group."""
    write_inventory([
        {"name": "pytest-" + key.replace("_", "-"), "host": "127.0.0.%d" % (i + 1),
         "driver": "icmp", "group": key, "timeout": 1.0}
        for i, (key, _label, _kind, _match) in enumerate(DEVICE_GROUPS)
    ])
    monkeypatch.setenv("HARBOR_LIVE", "1")
    r = client.post("/api/setup/sync")
    assert r.status_code == 200, r.text
    assert r.json()["synced"] == len(DEVICE_GROUPS), r.text


def test_device_group_match_exists_in_devices_table(one_device_per_group):
    rows = app_db.query("SELECT DISTINCT group_name FROM devices")
    names = {r["group_name"] for r in rows}
    for key, label, kind, match in DEVICE_GROUPS:
        assert match in names, (
            f"group {label!r} match {match!r} not in devices.group_name {sorted(names)}"
        )


def test_device_group_total_equals_row_count(client, one_device_per_group):
    totals = {g["key"]: g["total"] for g in client.get("/api/overview").json()["groups"]}
    for key, label, kind, match in DEVICE_GROUPS:
        n = app_db.query(
            "SELECT COUNT(*) AS n FROM devices WHERE group_name = ?", (match,)
        )[0]["n"]
        assert n == 1, f"group {label!r}: expected 1 synced row, found {n}"
        assert totals[key] == n, (
            f"group {label!r}: overview total {totals[key]} != devices rows {n}"
        )


def test_empty_db_reports_every_device_group_as_zero(client):
    groups = {g["key"]: g["total"] for g in client.get("/api/overview").json()["groups"]}
    for key, label, kind, match in DEVICE_GROUPS:
        assert groups[key] == 0, f"group {label!r} should be empty, got {groups[key]}"


