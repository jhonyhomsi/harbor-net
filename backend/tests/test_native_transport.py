"""Native RouterOS API transport, unit-tested without a real router."""
import pytest

from app.services import routeros
from app.services import routeros_native


def _conn(over=None):
    data = {
        "host": "192.0.2.10",
        "port": 8729,
        "use_tls": True,
        "verify_tls": True,
        "username": "admin",
        "password": "router-pw-123",
        "timeout": 5.0,
        "transport": "native_api",
    }
    if over:
        data.update(over)
    return data


@pytest.mark.asyncio
async def test_default_port_is_tls():
    kwargs = routeros_native._conn_kwargs(_conn({"port": None}))
    assert kwargs["port"] == 8729
    assert kwargs["use_ssl"] is True
    assert kwargs["plaintext_login"] is True


@pytest.mark.asyncio
async def test_plaintext_opt_in_uses_8728():
    kwargs = routeros_native._conn_kwargs(_conn({"use_tls": False, "port": None}))
    assert kwargs["port"] == 8728
    assert kwargs["use_ssl"] is False


@pytest.mark.asyncio
async def test_custom_port_preserved():
    kwargs = routeros_native._conn_kwargs(_conn({"port": 8730}))
    assert kwargs["port"] == 8730


@pytest.mark.asyncio
async def test_ipv6_host_stripped_of_brackets():
    kwargs = routeros_native._conn_kwargs(_conn({"host": "[2001:db8::1]", "port": None}))
    assert kwargs["host"] == "2001:db8::1"


@pytest.mark.asyncio
async def test_normalize_decodes_bytes_and_drops_id():
    assert routeros_native._normalize(b"hi") == "hi"
    assert routeros_native._normalize({".id": "*1", "name": "x"}) == {"name": "x"}
    assert routeros_native._normalize([b"a", {".id": "*1", "v": 1}]) == ["a", {"v": 1}]


@pytest.mark.asyncio
async def test_write_is_refused_before_socket():
    with pytest.raises(routeros.RouterOSError) as exc:
        await routeros_native.call(_conn(), "PUT", "ip/address", {"a": "b"})
    assert exc.value.kind == "path"


@pytest.mark.asyncio
async def test_non_get_is_refused():
    with pytest.raises(routeros.RouterOSError) as exc:
        await routeros_native.call(_conn(), "PATCH", "ip/address/*1", {"a": "b"})
    assert exc.value.kind == "path"


@pytest.mark.asyncio
async def test_non_allowlisted_read_is_refused():
    with pytest.raises(routeros.RouterOSError) as exc:
        await routeros_native.call(_conn(), "GET", "system/reboot")
    assert exc.value.kind == "path"


@pytest.mark.asyncio
async def test_allowlisted_read_proceeds_past_allowlist():
    # No real router is reachable, so the call fails at the connection stage,
    # but it must NOT be refused for being off the allowlist.
    with pytest.raises(routeros.RouterOSError) as exc:
        await routeros_native.call(_conn(), "GET", "system/identity")
    assert exc.value.kind != "path"
