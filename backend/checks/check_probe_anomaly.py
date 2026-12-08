import json
from fastapi.testclient import TestClient
from app.main import app

print("=== ROUTES ===")
for p in sorted({str(getattr(r, "path", None)) for r in app.routes}):
    print(p)

c = TestClient(app)

print("=== GET /api/drivers/status ===")
r = c.get("/api/drivers/status")
print(r.status_code)
print(json.dumps(r.json(), indent=2)[:2000])

print("=== GET /api/drivers/probe?limit=3 ===")
r = c.get("/api/drivers/probe", params={"limit": 3})
print(r.status_code)
body = r.json()
print(json.dumps(body, indent=2)[:4000])

print("=== MISMATCH CHECK ===")
if isinstance(body, list):
    items = body
elif isinstance(body, dict):
    items = body.get("results") or body.get("items") or body.get("devices") or []
else:
    items = []
print("item_count:", len(items))
bad = 0
for it in items:
    if not isinstance(it, dict):
        print("non-dict item:", repr(it)[:200]); continue
    d = it.get("device")
    extra = it.get("extra") if isinstance(it.get("extra"), dict) else {}
    n = extra.get("name")
    if n is None:
        print(f"device={d!r} extra.name=ABSENT")
    else:
        ok = (d == n)
        print(f"device={d!r} extra.name={n!r} match={ok}")
        if not ok:
            bad += 1
print("MISMATCHES:", bad)
print("VERDICT:", "PASS" if bad == 0 else "FAIL")
