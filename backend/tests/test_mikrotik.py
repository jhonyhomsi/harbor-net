"""MikroTik directory API, tested against an in-process RouterOS stub."""
import base64
import json

import httpx
import pytest


@pytest.fixture
def client(anon_client):
    return anon_client

from app.services import routeros

ROUTER_PW = "router-pw-123"
GOOD_AUTH = "Basic " + base64.b64encode(f"admin:{ROUTER_PW}".encode()).decode()
WRITES = ("PUT", "PATCH", "POST", "DELETE")


class Stub:
    def __init__(self):
        self.calls = []
        self.down = False
        self.rows = [{".id": "*1", "address": "10.200.0.1/24", "interface": "ether1", "disabled": "false"}]

    def writes(self):
        return [c for c in self.calls if c[0] in WRITES]

    def __call__(self, request):
        path = request.url.path[len("/rest/"):]
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, path, body))
        if self.down:
            raise httpx.ConnectError("connection refused")
        if request.headers.get("authorization") != GOOD_AUTH:
            return httpx.Response(401, json={"error": 401, "message": "Unauthorized"})
        if path == "system/identity":
            return httpx.Response(200, json={"name": "stub-router"})
        if path == "system/resource":
            return httpx.Response(200, json={"version": "7.15", "board-name": "hEX", "uptime": "1d"})
        if path == "ip/address" and request.method == "GET":
            return httpx.Response(200, json=self.rows)
        if path == "ip/address" and request.method == "PUT":
            return httpx.Response(201, json=dict(body, **{".id": "*2"}))
        if path == "ip/address/*1" and request.method == "PATCH":
            return httpx.Response(200, json=dict(self.rows[0], **body))
        if path == "ip/address/*1" and request.method == "DELETE":
            return httpx.Response(204)
        if path == "ppp/secret":
            return httpx.Response(200, json=[{".id": "*1", "name": "u1", "password": "topsecret"}])
        return httpx.Response(404, json={"error": 404, "message": "Not Found"})


@pytest.fixture
def stub(monkeypatch, tmp_path):
    monkeypatch.setenv("HARBOR_MIKROTIK_KEY_FILE", str(tmp_path / "keys" / "mikrotik.key"))
    s = Stub()
    monkeypatch.setattr(routeros, "TRANSPORT", httpx.MockTransport(s))
    return s


@pytest.fixture
def admin(client, stub):
    r = client.post("/api/auth/setup", json={"username": "admin", "password": "correct horse battery"})
    assert r.status_code == 200, r.text
    client.headers.update({"X-CSRF-Token": r.json()["csrf_token"]})
    return client


def _add(admin, **over):
    data = {"name": "School core", "host": "192.0.2.10", "username": "admin", "password": ROUTER_PW}
    data.update(over)
    return admin.post("/api/mikrotik/routers", json=data)


def test_everything_needs_sign_in(client, stub):
    assert client.get("/api/mikrotik/routers").status_code == 401
    assert client.get("/api/mikrotik/sections").status_code == 401
    assert client.post("/api/mikrotik/routers", json={}).status_code == 401
    assert client.get("/api/mikrotik/routers/1/section/ip-address").status_code == 401
    assert stub.calls == []


def test_change_without_csrf_token_is_refused(admin, db_query):
    assert _add(admin, name="x").status_code == 200
    admin.headers.pop("X-CSRF-Token")
    assert _add(admin, name="y").status_code == 403
    assert db_query("SELECT COUNT(*) FROM mikrotik_routers")[0][0] == 1


def test_add_router_never_returns_or_stores_the_plain_password(admin, db_query):
    r = _add(admin)
    assert r.status_code == 200, r.text
    assert ROUTER_PW not in r.text and "password" not in r.json()
    assert ROUTER_PW not in admin.get("/api/mikrotik/routers").text
    assert ROUTER_PW.encode() not in bytes(db_query("SELECT password_ciphertext FROM mikrotik_routers")[0][0])


def test_add_router_rejects_urls_and_bad_ports(admin, db_query):
    assert _add(admin, host="http://192.0.2.10/rest").status_code == 422
    assert _add(admin, port=70000).status_code == 422
    assert db_query("SELECT COUNT(*) FROM mikrotik_routers")[0][0] == 0


def test_connection_test_reports_identity_or_the_real_failure(admin, stub):
    rid = _add(admin).json()["id"]
    ok = admin.post(f"/api/mikrotik/routers/{rid}/test").json()
    assert ok["ok"] is True and ok["identity"] == "stub-router" and ok["version"] == "7.15"
    assert admin.get(f"/api/mikrotik/routers/{rid}").json()["last_test_ok"] == 1
    bad = _add(admin, name="wrong pw", password="nope").json()["id"]
    res = admin.post(f"/api/mikrotik/routers/{bad}/test").json()
    assert res["ok"] is False and res["kind"] == "auth"
    stub.down = True
    res = admin.post(f"/api/mikrotik/routers/{rid}/test").json()
    assert res["ok"] is False and res["kind"] == "unreachable"
    assert admin.get(f"/api/mikrotik/routers/{rid}").json()["last_test_ok"] == 0


def test_read_section_returns_router_rows_and_hides_secrets(admin):
    rid = _add(admin).json()["id"]
    body = admin.get(f"/api/mikrotik/routers/{rid}/section/ip-address").json()
    assert body["total"] == 1 and body["rows"][0]["address"] == "10.200.0.1/24"
    secrets = admin.get(f"/api/mikrotik/routers/{rid}/section/ppp-secret")
    assert "topsecret" not in secrets.text and secrets.json()["rows"][0]["password"] == "(hidden)"
    assert admin.get(f"/api/mikrotik/routers/{rid}/section/nope").status_code == 404


def test_unreachable_router_is_an_error_not_empty_data(admin, stub):
    rid = _add(admin).json()["id"]
    stub.down = True
    r = admin.get(f"/api/mikrotik/routers/{rid}/section/ip-address")
    assert r.status_code == 502 and r.json()["detail"]["kind"] == "unreachable"


def test_add_row_needs_confirm_then_is_sent_and_audited(admin, stub, db_query):
    rid = _add(admin).json()["id"]
    url = f"/api/mikrotik/routers/{rid}/section/ip-address"
    values = {"address": "10.200.9.1/24", "interface": "ether2"}
    assert admin.post(url, json={"values": values}).status_code == 400
    assert stub.writes() == []
    assert admin.post(url, json={"values": values, "confirm": True}).status_code == 200
    assert stub.writes() == [("PUT", "ip/address", values)]
    assert db_query("SELECT username, method, path, ok FROM mikrotik_audit") == [("admin", "PUT", "ip/address", 1)]


def test_edit_toggle_and_remove_row(admin, stub, db_query):
    rid = _add(admin).json()["id"]
    base = f"/api/mikrotik/routers/{rid}/section/ip-address"
    assert admin.patch(f"{base}/*1", json={"values": {"comment": "lab"}, "confirm": True}).status_code == 200
    assert admin.post(f"{base}/*1/disable", json={"confirm": True}).status_code == 200
    assert admin.delete(f"{base}/*1").status_code == 400
    assert admin.delete(f"{base}/*1", params={"confirm": "true"}).status_code == 200
    assert stub.writes() == [
        ("PATCH", "ip/address/*1", {"comment": "lab"}),
        ("PATCH", "ip/address/*1", {"disabled": "true"}),
        ("DELETE", "ip/address/*1", None),
    ]
    assert db_query("SELECT COUNT(*) FROM mikrotik_audit WHERE ok = 1")[0][0] == 3


def test_bad_row_ids_and_read_only_menus_are_refused(admin, stub):
    rid = _add(admin).json()["id"]
    base = f"/api/mikrotik/routers/{rid}/section"
    assert admin.patch(f"{base}/ip-address/1", json={"values": {"a": "b"}, "confirm": True}).status_code == 422
    assert admin.post(f"{base}/log", json={"values": {"a": "b"}, "confirm": True}).status_code == 405
    assert admin.post(f"{base}/ip-address", json={"values": {"bad key!": "x"}, "confirm": True}).status_code == 422
    assert stub.writes() == []


def test_failed_change_is_audited_as_failed(admin, stub, db_query):
    rid = _add(admin).json()["id"]
    stub.down = True
    r = admin.post(f"/api/mikrotik/routers/{rid}/section/ip-address",
                   json={"values": {"address": "10.200.9.1/24"}, "confirm": True})
    assert r.status_code == 502
    assert db_query("SELECT ok FROM mikrotik_audit") == [(0,)]


def test_command_box_is_disabled(admin, stub):
    rid = _add(admin).json()["id"]
    url = f"/api/mikrotik/routers/{rid}/command"
    # Every free-form call is refused before a socket opens, whatever the method
    # or path, and on both transports.
    assert admin.post(url, json={"method": "GET", "path": "system/identity"}).status_code == 405
    assert admin.post(url, json={"method": "GET", "path": "ip/../x"}).status_code == 405
    assert admin.post(url, json={"method": "TRACE", "path": "ip/address"}).status_code == 405
    assert admin.post(url, json={"method": "PUT", "path": "ip/address", "body": {"address": "1.1.1.1/32"}}).status_code == 405
    assert stub.calls == []


def test_osi_view_has_seven_layers_and_marks_missing_menus(admin):
    rid = _add(admin).json()["id"]
    layers = admin.get(f"/api/mikrotik/routers/{rid}/osi").json()["layers"]
    assert [layer["layer"] for layer in layers] == [1, 2, 3, 4, 5, 6, 7]
    items = {item["key"]: item for layer in layers for item in layer["items"]}
    assert items["ip-address"]["available"] is True and items["ip-address"]["count"] == 1
    assert items["interface"]["available"] is False and items["interface"]["message"]


def test_delete_router(admin):
    rid = _add(admin).json()["id"]
    assert admin.delete(f"/api/mikrotik/routers/{rid}").status_code == 200
    assert admin.get(f"/api/mikrotik/routers/{rid}").status_code == 404
    assert admin.get(f"/api/mikrotik/routers/{rid}/section/ip-address").status_code == 404


def test_native_transport_read_is_dispatched_and_write_is_refused(admin, stub, monkeypatch):
    """A router saved as native_api reads through the native transport and
    refuses every write before a socket is opened."""
    import app.services.routeros_native as native

    async def fake_call(conn, method, path, body=None, params=None):
        assert method == "GET"
        return [{".id": "*9", "name": "native-router"}]

    monkeypatch.setattr(native, "call", fake_call)
    rid = _add(admin, transport="native_api").json()["id"]

    # Allowlisted read goes out on the native transport.
    res = admin.get(f"/api/mikrotik/routers/{rid}/section/user").json()
    assert res["rows"][0]["name"] == "native-router"

    # The identity test also uses the native transport.
    info = admin.post(f"/api/mikrotik/routers/{rid}/test").json()
    assert info["ok"] is True

    # A write is refused server-side; the native call is never made.
    monkeypatch.setattr(native, "call", fake_call)
    r = admin.post(f"/api/mikrotik/routers/{rid}/section/user",
                   json={"values": {"name": "z"}, "confirm": True})
    assert r.status_code == 405
    assert stub.writes() == []


def test_native_command_rejected_before_network(admin, monkeypatch):
    """The free-form command box is closed for native-api routers too: every
    call, even an allowlisted GET, is refused before a socket opens."""
    import app.services.routeros_native as native

    async def fake_call(conn, method, path, body=None, params=None):
        raise AssertionError("native call must not be made")

    monkeypatch.setattr(native, "call", fake_call)
    rid = _add(admin, transport="native_api").json()["id"]
    url = f"/api/mikrotik/routers/{rid}/command"
    # Even an allowlisted read is refused, before the native call is made.
    r = admin.post(url, json={"method": "GET", "path": "system/reboot"})
    assert r.status_code == 405
    ok = admin.post(url, json={"method": "GET", "path": "user"})
    assert ok.status_code == 405
