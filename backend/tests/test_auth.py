"""Sign-in, sessions and CSRF for the management pages."""
import pytest


@pytest.fixture
def client(anon_client):
    return anon_client

from app.routers import auth as auth_router

PW = "correct horse battery"
NEW_PW = "another long password"


@pytest.fixture(autouse=True)
def _no_lockout():
    auth_router._FAILS.clear()
    yield
    auth_router._FAILS.clear()


def _setup(client, username="admin", password=PW):
    r = client.post("/api/auth/setup", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": r.json()["csrf_token"]}


def _login(client, password):
    return client.post("/api/auth/login", json={"username": "admin", "password": password})


def _signed_in(client):
    return client.get("/api/auth/session").json()["authenticated"]


def test_session_reports_setup_needed_on_empty_db(client):
    r = client.get("/api/auth/session")
    assert r.status_code == 200
    assert r.json() == {"authenticated": False, "setup_needed": True}


def test_setup_creates_first_admin_and_signs_in(client, db_query):
    headers = _setup(client)
    body = client.get("/api/auth/session").json()
    assert body["authenticated"] is True
    assert body["username"] == "admin"
    assert body["csrf_token"] == headers["X-CSRF-Token"]
    assert db_query("SELECT COUNT(*) FROM admin_users")[0][0] == 1


def test_setup_refused_once_an_admin_exists(client, db_query):
    _setup(client)
    r = client.post("/api/auth/setup", json={"username": "second", "password": PW})
    assert r.status_code == 409
    assert db_query("SELECT COUNT(*) FROM admin_users")[0][0] == 1


def test_setup_rejects_short_password(client, db_query):
    r = client.post("/api/auth/setup", json={"username": "admin", "password": "short"})
    assert r.status_code == 422
    assert db_query("SELECT COUNT(*) FROM admin_users")[0][0] == 0


def test_password_and_token_not_stored_in_plain_text(client, db_query):
    _setup(client)
    token = client.cookies.get("harbor_session")
    assert token
    salt, hashed = db_query("SELECT password_salt, password_hash FROM admin_users")[0]
    assert PW.encode() not in bytes(hashed)
    assert PW.encode() not in bytes(salt)
    assert db_query("SELECT COUNT(*) FROM auth_sessions WHERE token_hash = ?", (token,))[0][0] == 0


def test_cookie_is_httponly_and_samesite_strict(client):
    r = client.post("/api/auth/setup", json={"username": "admin", "password": PW})
    header = r.headers["set-cookie"].lower()
    assert "httponly" in header
    assert "samesite=strict" in header


def test_login_wrong_password_is_401(client):
    headers = _setup(client)
    client.post("/api/auth/logout", headers=headers)
    assert _login(client, "wrong password").status_code == 401
    assert _signed_in(client) is False


def test_login_then_logout(client):
    headers = _setup(client)
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert _signed_in(client) is False
    assert _login(client, PW).status_code == 200
    assert _signed_in(client) is True


def test_logout_without_csrf_token_is_403(client):
    _setup(client)
    assert client.post("/api/auth/logout").status_code == 403
    assert _signed_in(client) is True


def test_logout_when_signed_out_is_401(client):
    assert client.post("/api/auth/logout").status_code == 401


def test_change_password(client):
    headers = _setup(client)
    bad = client.post(
        "/api/auth/password",
        json={"current_password": "nope", "new_password": NEW_PW},
        headers=headers,
    )
    assert bad.status_code == 403
    ok = client.post(
        "/api/auth/password",
        json={"current_password": PW, "new_password": NEW_PW},
        headers=headers,
    )
    assert ok.status_code == 200
    client.post("/api/auth/logout", headers=headers)
    assert _login(client, PW).status_code == 401
    assert _login(client, NEW_PW).status_code == 200


def test_repeated_failures_lock_sign_in(client):
    headers = _setup(client)
    client.post("/api/auth/logout", headers=headers)
    for _ in range(auth_router.MAX_FAILS):
        assert _login(client, "wrong password").status_code == 401
    assert _login(client, PW).status_code == 429
