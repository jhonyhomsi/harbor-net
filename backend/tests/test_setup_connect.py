"""Tests for the setup-connect endpoints: vantage, check, discover, save."""
from __future__ import annotations

import os
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app




@pytest.fixture
def live_on():
    with patch.dict(os.environ, {"HARBOR_LIVE": "1"}):
        yield


@pytest.fixture
def live_off():
    env = {k: v for k, v in os.environ.items() if k != "HARBOR_LIVE"}
    with patch.dict(os.environ, env, clear=True):
        yield


class TestVantage:
    def test_vantage_returns_200(self, client):
        r = client.get("/api/setup/vantage")
        assert r.status_code == 200
        j = r.json()
        assert "hostname" in j
        assert "interfaces" in j
        assert "live_enabled" in j
        assert "inventory_file" in j

    def test_vantage_has_lan_interfaces(self, client):
        r = client.get("/api/setup/vantage")
        j = r.json()
        assert isinstance(j["interfaces"], list)
        lan = [i for i in j["interfaces"] if i["kind"] == "lan"]
        assert len(lan) > 0


class TestCheck:
    def test_check_localhost(self, client, live_on):
        r = client.post("/api/setup/check", json={"host": "127.0.0.1"})
        assert r.status_code == 200
        j = r.json()
        assert j["reachable"] is True
        assert j["host"] == "127.0.0.1"
        assert j["source"] == "live:icmp"

    def test_check_unroutable(self, client, live_on):
        r = client.post("/api/setup/check", json={"host": "192.0.2.1"})
        assert r.status_code == 200
        j = r.json()
        assert j["reachable"] is False
        assert j["error"] is not None

    def test_check_bad_host(self, client, live_on):
        r = client.post("/api/setup/check", json={"host": "-c 5; rm"})
        assert r.status_code == 400

    def test_check_empty_host(self, client, live_on):
        r = client.post("/api/setup/check", json={"host": ""})
        assert r.status_code == 400

    def test_check_live_off(self, client, live_off):
        r = client.post("/api/setup/check", json={"host": "127.0.0.1"})
        assert r.status_code == 409
        j = r.json()
        assert "setup_required" in str(j.get("detail", ""))


class TestDiscover:
    def test_discover_loopback(self, client, live_on):
        r = client.post("/api/setup/discover", json={"network": "127.0.0.0/29"})
        assert r.status_code == 200
        j = r.json()
        assert j["scanned"] > 0
        assert j["responded"] > 0
        assert j["source"] == "live:icmp"

    def test_discover_too_large(self, client, live_on):
        r = client.post("/api/setup/discover", json={"network": "10.200.0.0/16"})
        assert r.status_code == 400
        j = r.json()
        assert "256" in str(j["detail"])

    def test_discover_public_range(self, client, live_on):
        r = client.post("/api/setup/discover", json={"network": "8.8.8.0/29"})
        assert r.status_code == 400

    def test_discover_invalid(self, client, live_on):
        r = client.post("/api/setup/discover", json={"network": "not-a-network"})
        assert r.status_code == 400

    def test_discover_live_off(self, client, live_off):
        r = client.post("/api/setup/discover", json={"network": "127.0.0.0/29"})
        assert r.status_code == 409


class TestSaveDevice:
    def test_save_valid_icmp(self, client, live_on, tmp_path):
        """Save a valid ICMP device to a temp inventory file."""
        inv = tmp_path / "inventory.yml"
        inv.write_text("version: 1\ndefaults:\n  timeout: 3.0\ndevices:\n")
        with patch.dict(os.environ, {"HARBOR_INVENTORY": str(inv), "HARBOR_LIVE": "1"}):
            r = client.post("/api/setup/devices", json={
                "name": "test-sw-01",
                "host": "10.200.5.1",
                "driver": "icmp",
                "group": "switch",
                "site": "main",
                "timeout": 3.0,
                "refs": {}
            })
            assert r.status_code == 200
            j = r.json()
            assert j["ok"] is True
            assert j["wrote_anything"] is True
            assert j["device_count"] == 1
            assert "test-sw-01" in inv.read_text()

    def test_save_duplicate_name(self, client, live_on, tmp_path):
        inv = tmp_path / "inventory.yml"
        inv.write_text(
            "version: 1\ndefaults:\n  timeout: 3.0\n"
            "devices:\n  - name: sw-dup\n    host: 10.200.5.1\n    driver: icmp\n"
        )
        with patch.dict(os.environ, {"HARBOR_INVENTORY": str(inv), "HARBOR_LIVE": "1"}):
            r = client.post("/api/setup/devices", json={
                "name": "sw-dup",
                "host": "10.200.5.2",
                "driver": "icmp",
                "group": "switch",
                "site": "main",
                "timeout": 3.0,
                "refs": {}
            })
            assert r.status_code == 400
            assert "already exists" in str(r.json()["detail"])

    def test_save_literal_password_rejected(self, client, live_on, tmp_path):
        inv = tmp_path / "inventory.yml"
        inv.write_text("version: 1\ndefaults:\n  timeout: 3.0\ndevices:\n")
        with patch.dict(os.environ, {"HARBOR_INVENTORY": str(inv), "HARBOR_LIVE": "1"}):
            r = client.post("/api/setup/devices", json={
                "name": "sw-secret",
                "host": "10.200.5.1",
                "driver": "ssh",
                "group": "switch",
                "site": "main",
                "timeout": 3.0,
                "refs": {"ssh_password": "hunter2"}
            })
            assert r.status_code == 400
            assert "UPPER_CASE" in str(r.json()["detail"])

    def test_save_creates_backup(self, client, live_on, tmp_path):
        inv = tmp_path / "inventory.yml"
        inv.write_text(
            "version: 1\ndefaults:\n  timeout: 3.0\n"
            "devices:\n  - name: sw-old\n    host: 10.200.5.1\n    driver: icmp\n"
        )
        with patch.dict(os.environ, {"HARBOR_INVENTORY": str(inv), "HARBOR_LIVE": "1"}):
            r = client.post("/api/setup/devices", json={
                "name": "sw-new",
                "host": "10.200.5.2",
                "driver": "icmp",
                "group": "switch",
                "site": "main",
                "timeout": 3.0,
                "refs": {}
            })
            assert r.status_code == 200
            j = r.json()
            assert j["backup_file"] is not None
            assert Path(j["backup_file"]).exists()
            assert j["device_count"] == 2

    def test_save_ssh_with_refs(self, client, live_on, tmp_path):
        inv = tmp_path / "inventory.yml"
        inv.write_text("version: 1\ndefaults:\n  timeout: 3.0\ndevices:\n")
        with patch.dict(os.environ, {"HARBOR_INVENTORY": str(inv), "HARBOR_LIVE": "1"}):
            r = client.post("/api/setup/devices", json={
                "name": "sw-ssh-01",
                "host": "10.200.5.10",
                "driver": "ssh",
                "group": "switch",
                "site": "main",
                "timeout": 3.0,
                "refs": {
                    "ssh_username": "HARBOR_SSH_USER",
                    "ssh_password": "HARBOR_SSH_PASS"
                }
            })
            assert r.status_code == 200
            j = r.json()
            assert j["ok"] is True
            text = inv.read_text()
            assert "sw-ssh-01" in text
            assert "ssh_username" in text