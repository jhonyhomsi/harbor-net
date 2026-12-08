"""SSH driver allowlist check. Makes NO real SSH connection to any real host."""
import os

from app.drivers import available, get_driver
from app.drivers.base import DriverWriteForbidden
from app.drivers.ssh import CommandNotAllowed, validate_command

SAFE_SINK = "192.0.2.254"

fails = []


def check(label, cond):
    print(("PASS  " if cond else "FAIL  ") + label)
    if not cond:
        fails.append(label)


check("ssh driver registered", "ssh" in available())
Ssh = get_driver("ssh")

print()
print("--- commands that MUST be allowed ---")
for cmd in [
    "show version",
    "show interfaces status",
    "show ip interface brief",
    "show vlan brief",
    "show mac address-table",
    "show power inline",
    "show cdp neighbors detail",
    "display poe interface",
    "SHOW VERSION",
    "  show   version  ",
]:
    try:
        out = validate_command(cmd)
        print("  allowed: %-28r -> %r" % (cmd, out))
        check("allows %r" % cmd, True)
    except CommandNotAllowed as e:
        print("  BLOCKED: %-28r -> %s" % (cmd, e))
        check("allows %r (got blocked: %s)" % (cmd, e), False)

print()
print("--- commands that MUST be blocked ---")
DANGEROUS = [
    "configure terminal",
    "conf t",
    "write memory",
    "copy running-config startup-config",
    "reload",
    "reload in 5",
    "erase startup-config",
    "delete flash:config.txt",
    "interface gi1/0/1",
    "no shutdown",
    "shutdown",
    "set vlan 10",
    "clear counters",
    "debug ip packet",
    "username admin privilege 15 secret hunter2",
    "enable secret hunter2",
    "crypto key generate rsa",
    "show version; configure terminal",
    "show version && reload",
    "show version | configure",
    "show version > /tmp/x",
    "show version`reload`",
    "show version$(reload)",
    "boot system flash:bad.bin",
    "factory-reset all",
    "format flash:",
    "show bogus-subcommand-not-real",
    "",
    "   ",
]
for cmd in DANGEROUS:
    try:
        validate_command(cmd)
        print("  NOT BLOCKED: %r" % cmd)
        check("blocks %r" % cmd, False)
    except CommandNotAllowed as e:
        print("  blocked: %-45r -> %s" % (cmd, e))
        check("blocks %r" % cmd, True)

print()
print("--- write methods still blocked ---")
d = Ssh(SAFE_SINK, timeout=1)
for meth in ("write", "configure", "set_config", "apply_config"):
    try:
        getattr(d, meth)("x")
        check("%s() blocked" % meth, False)
    except DriverWriteForbidden:
        check("%s() raises DriverWriteForbidden" % meth, True)

print()
print("--- forbidden command is rejected BEFORE connecting ---")
os.environ["HARBOR_SSH_USER"] = "unit-test-user"
os.environ["HARBOR_SSH_PASS"] = "unit-test-placeholder"
try:
    d.run_show("configure terminal")
    check("run_show('configure terminal') raised", False)
except CommandNotAllowed as e:
    print("  run_show('configure terminal') -> CommandNotAllowed: %s" % e)
    check("run_show rejects config command without connecting", True)
os.environ.pop("HARBOR_SSH_USER", None)
os.environ.pop("HARBOR_SSH_PASS", None)

print()
print("--- missing credentials are reported, not raised ---")
r = d.run_show("show version")
print("  run_show('show version') with no creds -> %r" % r)
check("missing creds returns an error dict", isinstance(r, dict) and "error" in r)
check("error names the env vars", "HARBOR_SSH_USER" in r.get("error", ""))

print()
print("--- source code contains no config-mode helpers ---")
import app.drivers.ssh as ssh_mod
src = open(ssh_mod.__file__).read()
for bad in ("send_config_set", "config_mode", "save_config", "commit("):
    check("no %s in module" % bad, bad not in src)

print()
print("RESULT: %s" % ("ALL PASS" if not fails else "FAILURES: %s" % fails))
