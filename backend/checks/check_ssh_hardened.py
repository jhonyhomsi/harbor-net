from app.drivers.ssh import validate_command, CommandNotAllowed, ALLOWED_PATTERNS, DENY_TOKENS

MUST_DENY = [
    "show running-config",
    "show startup-config",
    "show running-config all",
    "show run",
    "SHOW RUNNING-CONFIG",
    "configure terminal",
    "write memory",
    "copy running-config startup-config",
    "reload",
    "factory-reset all",
    "reset",
    "clear counters",
    "erase startup-config",
    "show version; configure terminal",
    "show version && reload",
    "show version `reload`",
    "show version $(reload)",
    "show version | erase",
]
MUST_ALLOW = [
    "show version",
    "show interfaces status",
    "show vlan brief",
    "show power inline",
    "show ip interface brief",
    "show cdp neighbors detail",
    "display poe",
]

fails = []
print("=== MUST DENY ===")
for c in MUST_DENY:
    try:
        validate_command(c)
        print(f"{c!r}: ALLOWED  <-- FAIL")
        fails.append("deny:" + c)
    except CommandNotAllowed as e:
        print(f"{c!r}: DENIED ok ({e})")

print("=== MUST STILL ALLOW ===")
for c in MUST_ALLOW:
    try:
        out = validate_command(c)
        print(f"{c!r}: ALLOWED ok -> {out!r}")
    except CommandNotAllowed as e:
        print(f"{c!r}: DENIED  <-- FAIL ({e})")
        fails.append("allow:" + c)

print("=== STATIC ===")
joined = " ".join(ALLOWED_PATTERNS)
print("running-config in ALLOWED_PATTERNS:", "running-config" in joined)
print("startup-config in ALLOWED_PATTERNS:", "startup-config" in joined)
print("'reset' in DENY_TOKENS:", "reset" in DENY_TOKENS)
print("allowed pattern count:", len(ALLOWED_PATTERNS))
if "running-config" in joined or "startup-config" in joined:
    fails.append("static:config-dump-still-allowed")
if "reset" not in DENY_TOKENS:
    fails.append("static:no-reset-token")

print("=== RESULT ===")
print("FAILS:", fails)
print("VERDICT:", "ALL PASS" if not fails else "FAIL")
