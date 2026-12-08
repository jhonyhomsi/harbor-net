"""Device-setup tests: ref mapping, honest row source, setup API, sync labelling."""
import pytest
import yaml

from app.inventory import DeviceEntry
from app.drivers.resolver import driver_kwargs, unmapped_refs
from app.routers import network


def test_refs_map_to_driver_env_kwargs():
    snmp = DeviceEntry(name="sw-a", host="10.200.0.1", driver="snmp",
                       options={"port": 161}, refs={"snmp_community": "X_COMM"})
    kw = driver_kwargs(snmp)
    assert kw.get("community_env") == "X_COMM"
    assert kw.get("port") == 161

    ssh = DeviceEntry(name="sw-b", host="10.200.0.2", driver="ssh",
                      options={"timeout": 5},
                      refs={"ssh_username": "U_ENV", "ssh_password": "P_ENV"})
    kw = driver_kwargs(ssh)
    assert kw.get("username_env") == "U_ENV"
    assert kw.get("password_env") == "P_ENV"
    assert kw.get("timeout") == 5


def test_unknown_ref_key_is_reported():
    entry = DeviceEntry(name="sw-c", host="10.200.0.3", driver="icmp",
                        options={}, refs={"bogus_key": "SOME_ENV"})
    assert unmapped_refs(entry) == ["bogus_key"]


def test_device_rows_are_labelled_from_real_probes():
    rows = network._label(
        [
            {"name": "a", "last_reply": "2026-11-26T20:00:00+00:00", "probe_error": None},
            {"name": "b", "last_reply": None, "probe_error": "timed out"},
        ],
        "2026-11-27T00:00:00+00:00",
    )
    assert rows[0]["polled_at"] == "2026-11-26T20:00:00+00:00"
    assert rows[1]["polled_at"] == "2026-11-27T00:00:00+00:00"
    assert rows[1]["probe_error"] == "timed out"
    assert not hasattr(network, "_row_source")


def test_probe_with_live_off_says_what_to_set_up(client):
    r = client.post("/api/setup/probe/anything")
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert detail["code"] == "setup_required"
    assert detail["message"]
    assert detail["next_step"]
    assert "not implemented" not in r.text.lower()


def test_setup_inventory_reports_readiness(client):
    r = client.get("/api/setup/inventory")
    assert r.status_code == 200
    body = r.json()
    for key in ("live_enabled", "write_path", "device_count", "devices", "next_step"):
        assert key in body, f"missing key {key}"
    assert body["write_path"] == "disabled"


def test_setup_env_never_returns_values(client, monkeypatch):
    secret = "sup3rsecret-not-in-response"
    monkeypatch.setenv("HARBOR_SSH_PASS", secret)
    r = client.get("/api/setup/env")
    assert r.status_code == 200
    assert secret not in r.text
    assert r.json()["known"]["HARBOR_SSH_PASS"] is True


def test_probe_unknown_device_404(client, tmp_path, monkeypatch):
    inv = _write_inventory(tmp_path, "pytest-known", "192.0.2.254", "switch", 1.0)
    monkeypatch.setenv("HARBOR_INVENTORY", str(inv))
    monkeypatch.setenv("HARBOR_LIVE", "1")
    r = client.post("/api/setup/probe/definitely-not-a-device")
    assert r.status_code == 404
    assert "pytest-known" in r.text


def _write_inventory(tmp_path, name, host, group, timeout):
    path = tmp_path / "inventory.yaml"
    path.write_text(yaml.safe_dump({"devices": [
        {"name": name, "host": host, "driver": "icmp",
         "group": group, "timeout": timeout}]}))
    return path


def test_sync_unreachable_device_keeps_the_real_error(client, tmp_path, monkeypatch):
    inv = _write_inventory(tmp_path, "pytest-unreachable", "192.0.2.254", "switch", 1.0)
    monkeypatch.setenv("HARBOR_INVENTORY", str(inv))
    monkeypatch.setenv("HARBOR_LIVE", "1")
    r = client.post("/api/setup/sync")
    assert r.status_code == 200
    result = next(x for x in _results(r.json()) if x.get("name") == "pytest-unreachable")
    assert result["reachable"] is False
    assert result["status"] != "up"
    assert result["probe_error"]
    assert "data_source" not in result
    assert "fallback_reason" not in result
    rows = client.get("/api/devices").json()
    row = next(d for d in rows if d.get("name") == "pytest-unreachable")
    assert row["status"] != "up"
    assert row.get("probe_error")


def test_sync_reachable_localhost_is_up(client, tmp_path, monkeypatch):
    inv = _write_inventory(tmp_path, "pytest-localhost", "127.0.0.1", "server", 2.0)
    monkeypatch.setenv("HARBOR_INVENTORY", str(inv))
    monkeypatch.setenv("HARBOR_LIVE", "1")
    r = client.post("/api/setup/sync")
    assert r.status_code == 200
    result = next(x for x in _results(r.json()) if x.get("name") == "pytest-localhost")
    err = str(result.get("probe_error") or "")
    if result.get("reachable") is not True and any(
            s in err.lower() for s in ("permission", "operation not permitted", "socket")):
        pytest.skip(f"sandbox cannot send ICMP: {err}")
    assert result["reachable"] is True
    assert result["status"] == "up"
    assert not result["probe_error"]


def test_sync_is_idempotent(client, tmp_path, monkeypatch):
    inv = _write_inventory(tmp_path, "pytest-idem", "192.0.2.254", "switch", 1.0)
    monkeypatch.setenv("HARBOR_INVENTORY", str(inv))
    monkeypatch.setenv("HARBOR_LIVE", "1")
    first = client.post("/api/setup/sync").json()
    second = client.post("/api/setup/sync").json()
    assert first.get("created", 0) >= 1
    assert second.get("created") == 0


def test_write_path_stays_disabled_in_live_mode(client, monkeypatch):
    monkeypatch.setenv("HARBOR_LIVE", "1")
    assert client.get("/api/drivers/status").json()["write_path"] == "disabled"
    assert client.get("/api/setup/inventory").json()["write_path"] == "disabled"


def _results(body):
    if isinstance(body, dict):
        for key in ("results", "devices", "items"):
            if isinstance(body.get(key), list):
                return body[key]
    return body if isinstance(body, list) else []
