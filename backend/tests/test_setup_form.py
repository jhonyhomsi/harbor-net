"""The add-device form generates YAML and nothing else.

These lock in the two promises made to the user: the console never writes
their device config, and it never accepts a credential value.
"""
from __future__ import annotations

import hashlib

import pytest
import yaml
from fastapi.testclient import TestClient

from app.inventory import LOCAL_FILE, load_inventory
from app.main import app


VALID_ICMP = {
    "name": "sw-test-01",
    "host": "10.99.0.1",
    "driver": "icmp",
    "group": "switch",
    "site": "test-site",
    "timeout": 2.5,
}


def _inventory_digest() -> str | None:
    if not LOCAL_FILE.exists():
        return None
    return hashlib.md5(LOCAL_FILE.read_bytes()).hexdigest()


def test_form_options_advertise_no_writes_no_credentials(client):
    body = client.get("/api/setup/form-options").json()
    assert body["writes_file"] is False
    assert body["accepts_credentials"] is False
    assert [d["value"] for d in body["drivers"]] == ["icmp", "snmp", "ssh"]


def test_generate_returns_yaml_and_claims_no_write(client):
    body = client.post("/api/setup/generate", json=VALID_ICMP).json()
    assert body["ok"] is True
    assert body["wrote_anything"] is False
    assert body["loader_accepted"] is True
    assert "sw-test-01" in body["device_yaml"]
    assert "10.99.0.1" in body["device_yaml"]


def test_generate_never_touches_the_inventory_file(client):
    before = _inventory_digest()
    for i in range(5):
        payload = dict(VALID_ICMP, name="sw-loop-%d" % i)
        client.post("/api/setup/generate", json=payload)
    assert _inventory_digest() == before


def test_generated_yaml_is_valid_yaml_and_round_trips(client, tmp_path):
    body = client.post("/api/setup/generate", json=VALID_ICMP).json()
    parsed = yaml.safe_load(body["full_file_yaml"])
    assert parsed["devices"][0]["name"] == "sw-test-01"
    assert parsed["devices"][0]["driver"] == "icmp"

    target = tmp_path / "generated.yml"
    target.write_text(body["full_file_yaml"])
    inv = load_inventory(str(target))
    device = inv.by_name("sw-test-01")
    assert device is not None
    assert device.host == "10.99.0.1"
    assert device.driver == "icmp"


@pytest.mark.parametrize(
    "secret",
    ["Hunter2!", "public", "s3cr3t-pass", "admin123", "lowercase_name"],
)
def test_refs_reject_credential_values(client, secret):
    payload = dict(VALID_ICMP, driver="ssh", refs={"ssh_password": secret})
    resp = client.post("/api/setup/generate", json=payload)
    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert detail["wrote_anything"] is False
    assert any("environment variable NAME" in e for e in detail["errors"])
    assert secret not in " ".join(detail["errors"]) or secret.isupper()


def test_refs_accept_env_var_names(client):
    payload = dict(
        VALID_ICMP,
        driver="ssh",
        refs={"ssh_username": "HARBOR_SSH_USER", "ssh_password": "HARBOR_SSH_PASS"},
    )
    body = client.post("/api/setup/generate", json=payload).json()
    assert body["ok"] is True
    assert "HARBOR_SSH_PASS" in body["device_yaml"]


def test_unknown_ref_key_is_rejected(client):
    payload = dict(VALID_ICMP, driver="snmp", refs={"api_token": "SOME_VAR"})
    resp = client.post("/api/setup/generate", json=payload)
    assert resp.status_code == 400
    assert any("cannot be passed" in e for e in resp.json()["detail"]["errors"])


def test_extra_fields_are_forbidden(client):
    payload = dict(VALID_ICMP, password="letmein")
    assert client.post("/api/setup/generate", json=payload).status_code == 422


@pytest.mark.parametrize(
    "patch,needle",
    [
        ({"driver": "telnet"}, "driver"),
        ({"group": "toaster"}, "group"),
        ({"name": "bad name!"}, "name"),
        ({"name": ""}, "name is required"),
        ({"host": ""}, "host is required"),
        ({"timeout": 999}, "timeout"),
        ({"timeout": 0}, "timeout"),
    ],
)
def test_invalid_input_is_rejected(client, patch, needle):
    resp = client.post("/api/setup/generate", json=dict(VALID_ICMP, **patch))
    assert resp.status_code == 400
    assert any(needle in e for e in resp.json()["detail"]["errors"])


def test_generator_module_has_no_write_primitive():
    source = (
        __import__("pathlib").Path("app/routers/setup_form.py").read_text()
    )
    for forbidden in ["write_text(", "LOCAL_FILE.open", "shutil.copy", "os.replace"]:
        assert forbidden not in source, forbidden
