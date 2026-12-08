"""Unit check for the read-only driver contract. No network access."""
from app.drivers import (
    DriverError,
    DriverWriteForbidden,
    NullDriver,
    ReadOnlyDriver,
    available,
    get_driver,
)

fails = []


def check(label, cond):
    print(("PASS  " if cond else "FAIL  ") + label)
    if not cond:
        fails.append(label)


d = NullDriver("10.200.0.1", timeout=1.5)
p = d.probe()
check("NullDriver.probe returns unreachable", p.reachable is False)
check("probe source is 'null'", p.source == "null")
check("probe carries host", p.host == "10.200.0.1")
check("probe has polled_at", bool(p.polled_at))
check("probe has error text", bool(p.error))
check("to_dict has expected keys",
      set(p.to_dict()) >= {"host", "reachable", "source", "polled_at", "latency_ms", "error", "extra"})
check("timeout coerced to float", isinstance(d.timeout, float) and d.timeout == 1.5)

for meth in ("write", "configure", "set_config", "apply_config"):
    try:
        getattr(d, meth)("anything")
        check("%s() is blocked" % meth, False)
    except DriverWriteForbidden:
        check("%s() raises DriverWriteForbidden" % meth, True)
    except Exception as e:
        check("%s() raises DriverWriteForbidden (got %s)" % (meth, type(e).__name__), False)

try:
    d.read("interfaces")
    check("unsupported read raises", False)
except DriverError:
    check("unsupported read raises DriverError subclass", True)

check("registry exposes null", "null" in available())
check("get_driver('null') works", get_driver("null") is NullDriver)
try:
    get_driver("nope")
    check("unknown driver raises", False)
except DriverError:
    check("unknown driver raises DriverError", True)

try:
    ReadOnlyDriver("1.2.3.4")
    check("ReadOnlyDriver is abstract", False)
except TypeError:
    check("ReadOnlyDriver cannot be instantiated", True)

print()
print("RESULT: %s" % ("ALL PASS" if not fails else "FAILURES: %s" % fails))
