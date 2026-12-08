"""Drivers are read-only: writes raise, SSH/SNMP inputs are allowlisted."""
import inspect
import pathlib
import re

import pytest

from app.drivers.base import DriverWriteForbidden, ReadOnlyDriver
from app.drivers.icmp import IcmpDriver
from app.drivers.snmp import READ_OIDS, WALK_OIDS, SnmpDriver, SnmpForbiddenOperation, _check_oid
from app.drivers.ssh import CommandNotAllowed, SshDriver, validate_command

APP_DIR = pathlib.Path(__file__).resolve().parent.parent / "app"
DRIVER_CLASSES = [IcmpDriver, SnmpDriver, SshDriver]


def _base_write_methods():
    """Methods on ReadOnlyDriver whose body raises DriverWriteForbidden."""
    names = []
    for name, fn in vars(ReadOnlyDriver).items():
        if callable(fn) and "DriverWriteForbidden" in inspect.getsource(fn):
            names.append(name)
    return names


WRITE_METHODS = _base_write_methods()


def test_base_defines_write_methods():
    assert WRITE_METHODS, "ReadOnlyDriver defines no write-style method"


@pytest.mark.parametrize("cls", DRIVER_CLASSES, ids=lambda c: c.__name__)
@pytest.mark.parametrize("method", WRITE_METHODS)
def test_driver_write_forbidden(cls, method, tripwire):
    drv = cls("192.0.2.1", timeout=0.1)
    tripwire.phase("write")
    with pytest.raises(DriverWriteForbidden):
        getattr(drv, method)("interface Gi1/0/14", "power inline never")
    assert tripwire.net_events("write") == []


def test_snmp_set_forbidden(tripwire):
    drv = SnmpDriver("192.0.2.1", timeout=0.1)
    tripwire.phase("set")
    with pytest.raises(SnmpForbiddenOperation):
        drv.snmp_set("1.3.6.1.2.1.1.5.0", "pwned")
    assert tripwire.net_events("set") == []


REJECTED = [
    "show running-config",
    "show startup-config",
    "reset",
    "factory-reset",
    "configure terminal",
    "write memory",
    "show version ; reload",
    "show version | include x",  # rejected: '|' is in UNSAFE_CHARS
    "show version\nreload",
]


@pytest.mark.parametrize("cmd", REJECTED)
def test_ssh_rejects(cmd):
    with pytest.raises(CommandNotAllowed):
        validate_command(cmd)


def test_ssh_accepts_show_interfaces_status():
    assert validate_command("show interfaces status") == "show interfaces status"


def test_snmp_rejects_unlisted_oid():
    with pytest.raises(SnmpForbiddenOperation):
        _check_oid("1.3.6.1.4.1.9.9.9")


def test_snmp_accepts_listed_oid():
    oid = READ_OIDS["sysDescr"]
    assert _check_oid(oid) == oid
    walk = next(iter(WALK_OIDS.values()))
    assert _check_oid(walk) == walk


WRITE_TOKENS = re.compile(r"set_cmd|send_config_set|config_mode|save_config")


def test_no_write_api_names_in_app():
    hits = []
    for p in APP_DIR.rglob("*"):
        if not p.is_file() or "__pycache__" in p.parts:
            continue
        text = p.read_text(errors="ignore")
        for m in WRITE_TOKENS.finditer(text):
            hits.append("%s: %s" % (p.relative_to(APP_DIR), m.group(0)))
    assert hits == [], hits
