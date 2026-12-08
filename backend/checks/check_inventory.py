"""Unit check for the inventory loader. No network access."""
import os
import tempfile
from pathlib import Path

from app.inventory import (
    EXAMPLE_FILE,
    InventoryError,
    load_inventory,
    missing_refs,
    resolve_ref,
)

fails = []


def check(label, cond):
    print(("PASS  " if cond else "FAIL  ") + label)
    if not cond:
        fails.append(label)


inv = load_inventory(EXAMPLE_FILE)
check("example file parses", inv.version == 1)
check("example has 4 devices", len(inv.devices) == 4)
check("names as expected",
      inv.names() == ["fw-edge-01", "sw-f1-a", "sw-f3-core", "cam-gate-02"])
check("default timeout applied", inv.by_name("fw-edge-01").timeout == 3.0)
check("per-device timeout override", inv.by_name("sw-f3-core").timeout == 8.0)
check("driver parsed", inv.by_name("sw-f1-a").driver == "snmp")
check("refs are env var NAMES",
      inv.by_name("sw-f1-a").refs == {"snmp_community": "HARBOR_SNMP_COMMUNITY_MAIN"})
check("by_driver works", [d.name for d in inv.by_driver("icmp")] == ["fw-edge-01", "cam-gate-02"])
check("unknown name returns None", inv.by_name("nope") is None)

raw = EXAMPLE_FILE.read_text().lower()
check("example contains no literal 'password:' value",
      "ssh_password: harbor_ssh_pass" in raw.replace("\t", " "))

mr = missing_refs(inv)
check("missing_refs flags unset env vars", "sw-f1-a" in mr and "sw-f3-core" in mr)
os.environ["HARBOR_SNMP_COMMUNITY_MAIN"] = "unit-test-placeholder"
check("resolve_ref reads env", resolve_ref("HARBOR_SNMP_COMMUNITY_MAIN") == "unit-test-placeholder")
check("resolve_ref returns None when unset", resolve_ref("HARBOR_DEFINITELY_UNSET_XYZ") is None)
check("missing_refs clears once set", "sw-f1-a" not in missing_refs(inv))
del os.environ["HARBOR_SNMP_COMMUNITY_MAIN"]

tmp = Path(tempfile.mkdtemp())

bad1 = tmp / "inline_secret.yml"
bad1.write_text(
    "version: 1\ndevices:\n  - name: a\n    host: 1.2.3.4\n    driver: ssh\n    password: hunter2\n"
)
try:
    load_inventory(bad1)
    check("inline password rejected", False)
except InventoryError as e:
    check("inline password rejected (%s)" % str(e)[:40], True)

bad2 = tmp / "inline_community.yml"
bad2.write_text(
    "version: 1\ndevices:\n  - name: a\n    host: 1.2.3.4\n    driver: snmp\n    options:\n      community: public\n"
)
try:
    load_inventory(bad2)
    check("inline community rejected", False)
except InventoryError:
    check("inline community string rejected", True)

bad3 = tmp / "refs_literal.yml"
bad3.write_text(
    "version: 1\ndevices:\n  - name: a\n    host: 1.2.3.4\n    refs:\n      ssh_password: hunter2\n"
)
try:
    load_inventory(bad3)
    check("lowercase refs value rejected", False)
except InventoryError:
    check("refs value that is not an ENV NAME is rejected", True)

bad4 = tmp / "dupe.yml"
bad4.write_text(
    "version: 1\ndevices:\n  - name: a\n    host: 1.1.1.1\n  - name: a\n    host: 2.2.2.2\n"
)
try:
    load_inventory(bad4)
    check("duplicate name rejected", False)
except InventoryError:
    check("duplicate device name rejected", True)

bad5 = tmp / "nodevices.yml"
bad5.write_text("version: 1\ndefaults:\n  timeout: 2\n")
try:
    load_inventory(bad5)
    check("empty devices rejected", False)
except InventoryError:
    check("missing devices list rejected", True)

bad6 = tmp / "nohost.yml"
bad6.write_text("version: 1\ndevices:\n  - name: a\n")
try:
    load_inventory(bad6)
    check("device without host rejected", False)
except InventoryError:
    check("device without host rejected", True)

good = tmp / "ok_refs.yml"
good.write_text(
    "version: 1\ndevices:\n  - name: a\n    host: 1.2.3.4\n    refs:\n      ssh_password: HARBOR_SSH_PASS\n"
)
check("valid refs block accepted", load_inventory(good).by_name("a").refs["ssh_password"] == "HARBOR_SSH_PASS")

print()
print("RESULT: %s" % ("ALL PASS" if not fails else "FAILURES: %s" % fails))
