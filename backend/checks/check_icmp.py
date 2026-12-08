"""ICMP driver check. Contacts ONLY loopback, the local gateway, and TEST-NET-1."""
from app.drivers import available, get_driver
from app.drivers.base import DriverWriteForbidden

SAFE_UP = ["127.0.0.1", "172.26.0.1"]
SAFE_DOWN = ["192.0.2.254"]

fails = []


def check(label, cond):
    print(("PASS  " if cond else "FAIL  ") + label)
    if not cond:
        fails.append(label)


check("icmp driver is registered", "icmp" in available())
Icmp = get_driver("icmp")

print()
print("--- reachable targets (expect reachable=True) ---")
for host in SAFE_UP:
    p = Icmp(host, timeout=2).probe()
    print("  %-14s reachable=%-5s latency_ms=%-8s source=%-10s rc=%s err=%s"
          % (host, p.reachable, p.latency_ms, p.source,
             p.extra.get("returncode"), p.error))
    check("%s reachable" % host, p.reachable is True)
    check("%s reports latency" % host, isinstance(p.latency_ms, float))
    check("%s source is live:icmp" % host, p.source == "live:icmp")
    check("%s has polled_at" % host, bool(p.polled_at))

print()
print("--- unreachable target (expect reachable=False, no exception) ---")
for host in SAFE_DOWN:
    p = Icmp(host, timeout=2).probe()
    print("  %-14s reachable=%-5s latency_ms=%-8s err=%s"
          % (host, p.reachable, p.latency_ms, p.error))
    check("%s not reachable" % host, p.reachable is False)
    check("%s returned a probe instead of raising" % host, p.host == host)
    check("%s carries an error string" % host, bool(p.error))

print()
print("--- invalid host handling ---")
p = Icmp("not a host!!", timeout=1).probe()
print("  invalid        reachable=%s err=%s" % (p.reachable, p.error))
check("invalid host rejected without network call", p.reachable is False and p.error == "invalid host")

print()
print("--- write path still blocked ---")
d = Icmp("127.0.0.1", timeout=1)
for meth in ("write", "configure", "set_config", "apply_config"):
    try:
        getattr(d, meth)("x")
        check("%s() blocked" % meth, False)
    except DriverWriteForbidden:
        check("%s() raises DriverWriteForbidden" % meth, True)

print()
print("--- read() dispatch ---")
r = d.read("ping")
check("read('ping') returns a dict with reachable", isinstance(r, dict) and "reachable" in r)
try:
    d.read("interfaces")
    check("unsupported read raises", False)
except Exception as e:
    check("unsupported read raises (%s)" % type(e).__name__, True)

print()
print("RESULT: %s" % ("ALL PASS" if not fails else "FAILURES: %s" % fails))
