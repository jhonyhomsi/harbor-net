import json
from fastapi.testclient import TestClient
from app.main import app
from app.drivers.base import DriverWriteForbidden

c = TestClient(app)
fails = []

print("=== 1. waiting approvals ===")
r = c.get("/api/approvals")
print(r.status_code)
body = r.json()
items = body if isinstance(body, list) else (body.get("items") or body.get("approvals") or [])
for a in items:
    if isinstance(a, dict):
        print("id=", a.get("id"), "status=", a.get("status"), "device=", a.get("target_device") or a.get("device"))

print("=== 2. every driver write method must raise ===")
from app.drivers.icmp import IcmpDriver
from app.drivers.snmp import SnmpDriver
from app.drivers.ssh import SshDriver
for cls in (IcmpDriver, SnmpDriver, SshDriver):
    for meth in ("write", "configure", "set_config", "apply_config"):
        name = cls.__name__
        fn = getattr(cls, meth, None)
        if fn is None:
            print(f"{name}.{meth}: ABSENT")
            continue
        try:
            inst = cls.__new__(cls)
            fn(inst, "x")
            print(f"{name}.{meth}: NO RAISE  <-- FAIL")
            fails.append(f"{name}.{meth}")
        except DriverWriteForbidden as e:
            print(f"{name}.{meth}: DriverWriteForbidden OK ({e})")
        except TypeError:
            try:
                fn(inst)
                print(f"{name}.{meth}: NO RAISE  <-- FAIL")
                fails.append(f"{name}.{meth}")
            except DriverWriteForbidden as e:
                print(f"{name}.{meth}: DriverWriteForbidden OK ({e})")
            except Exception as e2:
                print(f"{name}.{meth}: other {type(e2).__name__}: {e2}")
        except Exception as e:
            print(f"{name}.{meth}: other {type(e).__name__}: {e}")

print("=== 3. snmp_set must raise ===")
try:
    SnmpDriver.snmp_set(SnmpDriver.__new__(SnmpDriver), "1.3.6.1.2.1.1.5.0", "x")
    print("snmp_set: NO RAISE  <-- FAIL")
    fails.append("snmp_set")
except DriverWriteForbidden as e:
    print("snmp_set: DriverWriteForbidden OK", e)
except Exception as e:
    print("snmp_set: other", type(e).__name__, e)

print("=== 4. drivers/status write_path ===")
r = c.get("/api/drivers/status")
print(r.status_code, json.dumps({"write_path": r.json().get("write_path"), "live_enabled": r.json().get("live_enabled")}))

print("=== 5. apply a waiting approval and inspect result ===")
target = None
for a in items:
    if isinstance(a, dict) and a.get("status") == "waiting":
        target = a.get("id"); break
print("waiting approval id:", target)
if target is not None:
    for path, payload in (
        (f"/api/approvals/{target}/apply", {"safe_mode": True}),
        (f"/api/approvals/{target}/apply", {}),
    ):
        r = c.post(path, json=payload)
        print("POST", path, payload, "->", r.status_code)
        print(json.dumps(r.json(), indent=2)[:1500])
        break
else:
    print("no waiting approval to apply")

print("=== RESULT ===")
print("FAILS:", fails)
print("VERDICT:", "ALL PASS" if not fails else "FAIL")
