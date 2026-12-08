"""SNMP driver safety check. Only ever contacts 192.0.2.254 (unroutable TEST-NET-1)."""
import os

from app.drivers import available, get_driver
from app.drivers.base import DriverWriteForbidden, UnsupportedOperation
from app.drivers.snmp import READ_OIDS, WALK_OIDS, SnmpForbiddenOperation, _check_oid

SAFE_SINK = "192.0.2.254"

fails = []


def check(label, cond):
    print(("PASS  " if cond else "FAIL  ") + label)
    if not cond:
        fails.append(label)


check("snmp driver registered", "snmp" in available())
Snmp = get_driver("snmp")

print()
print("--- there is no SET path ---")
d = Snmp(SAFE_SINK, timeout=1)
for meth in ("write", "configure", "set_config", "apply_config"):
    try:
        getattr(d, meth)("x")
        check("%s() blocked" % meth, False)
    except DriverWriteForbidden:
        check("%s() raises DriverWriteForbidden" % meth, True)
try:
    d.snmp_set("1.3.6.1.2.1.1.5.0", "evil")
    check("snmp_set blocked", False)
except SnmpForbiddenOperation:
    check("snmp_set() raises SnmpForbiddenOperation", True)

import app.drivers.snmp as snmp_mod
src = open(snmp_mod.__file__).read()
check("module contains no set_cmd import", "set_cmd" not in src)
check("module contains no SetRequest", "SetRequest" not in src)

print()
print("--- OID allowlist ---")
check("sysName allowed", _check_oid(READ_OIDS["sysName"]) == READ_OIDS["sysName"])
check("ifOperStatus allowed", _check_oid(WALK_OIDS["ifOperStatus"]) == WALK_OIDS["ifOperStatus"])
for bad, why in [
    ("1.3.6.1.2.1.1.9.0", "not on allowlist"),
    ("1.3.6.1.4.1.9.2.1.53.0", "vendor write OID"),
    ("not-an-oid", "malformed"),
    ("", "empty"),
]:
    try:
        _check_oid(bad)
        check("rejects %s (%s)" % (bad, why), False)
    except SnmpForbiddenOperation:
        check("rejects %r (%s)" % (bad, why), True)

print()
print("--- credential handling ---")
os.environ.pop("HARBOR_SNMP_COMMUNITY", None)
p = Snmp(SAFE_SINK, timeout=1).probe()
print("  no-community probe -> reachable=%s error=%r" % (p.reachable, p.error))
check("probe without community does not raise", p.host == SAFE_SINK)
check("probe without community is unreachable", p.reachable is False)
check("error names the missing env var", "HARBOR_SNMP_COMMUNITY" in (p.error or ""))

print()
print("--- timeout path against unroutable 192.0.2.254 ---")
os.environ["HARBOR_SNMP_COMMUNITY"] = "unit-test-placeholder"
p = Snmp(SAFE_SINK, timeout=1).probe()
print("  probe -> reachable=%s" % p.reachable)
print("  probe.error = %r" % p.error)
print("  probe.source = %r" % p.source)
check("unroutable host returns a probe instead of raising", p.host == SAFE_SINK)
check("unroutable host is not reachable", p.reachable is False)
check("source is live:snmp", p.source == "live:snmp")
check("an error string was captured", bool(p.error))

r = Snmp(SAFE_SINK, timeout=1).read("system")
print("  read('system') -> %r" % r)
check("read('system') returns dict without raising", isinstance(r, dict))

r2 = Snmp(SAFE_SINK, timeout=1).read("interfaces")
check("read('interfaces') is a no-op stub", isinstance(r2, dict) and "walk_oids" in r2)

try:
    Snmp(SAFE_SINK).read("bogus")
    check("unsupported read raises", False)
except UnsupportedOperation:
    check("unsupported read raises UnsupportedOperation", True)

os.environ.pop("HARBOR_SNMP_COMMUNITY", None)

print()
print("RESULT: %s" % ("ALL PASS" if not fails else "FAILURES: %s" % fails))
