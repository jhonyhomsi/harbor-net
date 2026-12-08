"""Regression tests: Console, Network, Approvals pages and all data APIs require login."""
from __future__ import annotations

import pytest


PROTECTED_PAGES = [
    ("/", "/"),
    ("/index.html", "/index.html"),
    ("/network.html", "/network.html"),
    ("/approval.html", "/approval.html"),
    ("/mikrotik", "/mikrotik"),
]

PUBLIC_URLS = [
    "/login",
    "/style.css",
    "/static/session.js",
    "/api/health",
    "/api/auth/session",
]

PROTECTED_GET_APIS = [
    "/api/overview",
    "/api/devices",
    "/api/vlans",
    "/api/sites",
    "/api/activity",
    "/api/ports",
    "/api/messages",
    "/api/tool_results",
    "/api/approvals",
    "/api/vouchers",
    "/api/drivers/status",
    "/api/drivers/probe",
    "/api/setup/inventory",
    "/api/setup/env",
    "/api/setup/form-options",
    "/api/setup/vantage",
]

PROTECTED_POST_APIS = [
    ("/api/poll", {}),
    ("/api/messages", {"body": "hello"}),
    ("/api/tools/switch_port_status", {"device": "sw1"}),
    ("/api/tools/ping_sweep", {}),
    ("/api/approvals/1/approve", {}),
    ("/api/approvals/1/reject", {}),
    ("/api/approvals/1/apply", {}),
    ("/api/vouchers", {"count": 1}),
    ("/api/setup/sync", {}),
    ("/api/setup/generate", {"name": "r1", "host": "10.200.0.1", "driver": "icmp", "group": "switch"}),
    ("/api/setup/check", {"host": "127.0.0.1"}),
    ("/api/setup/discover", {"cidr": "127.0.0.0/30"}),
    ("/api/setup/devices", {"name": "r1", "host": "10.200.0.1", "driver": "icmp", "group": "switch"}),
]


@pytest.mark.parametrize("path,expected_next", PROTECTED_PAGES)
def test_pages_redirect_to_login_when_signed_out(anon_client, path, expected_next):
    r = anon_client.get(path, follow_redirects=False)
    assert r.status_code == 303, f"{path} returned {r.status_code}"
    assert r.headers["location"] == f"/login?next={expected_next}"


@pytest.mark.parametrize("path", PUBLIC_URLS)
def test_public_urls_remain_open_when_signed_out(anon_client, path):
    r = anon_client.get(path, follow_redirects=False)
    assert r.status_code == 200, f"{path} returned {r.status_code}"


@pytest.mark.parametrize("path", PROTECTED_GET_APIS)
def test_data_get_endpoints_require_login(anon_client, path):
    r = anon_client.get(path)
    assert r.status_code == 401, f"GET {path} returned {r.status_code}"


@pytest.mark.parametrize("path,payload", PROTECTED_POST_APIS)
def test_data_post_endpoints_require_login(anon_client, path, payload):
    r = anon_client.post(path, json=payload)
    assert r.status_code == 401, f"POST {path} returned {r.status_code}"


@pytest.mark.parametrize("path,payload", PROTECTED_POST_APIS)
def test_data_post_endpoints_require_csrf_when_signed_in(client, path, payload):
    csrf = client.headers.pop("X-CSRF-Token", None)
    try:
        r = client.post(path, json=payload)
        assert r.status_code == 403, f"POST {path} without CSRF returned {r.status_code}"
    finally:
        if csrf is not None:
            client.headers["X-CSRF-Token"] = csrf


@pytest.mark.parametrize("path", ["/", "/index.html", "/network.html", "/approval.html"])
def test_pages_serve_session_script_and_signout_when_signed_in(client, path):
    r = client.get(path)
    assert r.status_code == 200, f"{path} returned {r.status_code}"
    assert "/static/session.js" in r.text
    assert 'id="harbor-user"' in r.text
    assert 'id="harbor-signout"' in r.text
