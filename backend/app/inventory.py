"""Device inventory loading for Harbor Net.

Secrets never live in the inventory file. A device may only *reference* an
environment variable by name, under its ``refs`` block. The loader refuses to
parse a file that contains a literal password, community string or key.
"""
from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
LOCAL_FILE = CONFIG_DIR / "inventory.local.yml"
SHARED_FILE = CONFIG_DIR / "inventory.yml"
EXAMPLE_FILE = CONFIG_DIR / "inventory.example.yml"

SECRET_KEY_HINTS = (
    "password",
    "passwd",
    "secret",
    "token",
    "community",
    "passphrase",
    "private_key",
    "privatekey",
    "api_key",
    "apikey",
)

ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")


class InventoryError(Exception):
    """The inventory file is missing, malformed, or contains inline secrets."""


@dataclass
class DeviceEntry:
    name: str
    host: str
    driver: str = "icmp"
    group: str | None = None
    site: str | None = None
    timeout: float = 3.0
    options: dict[str, Any] = field(default_factory=dict)
    refs: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Inventory:
    version: int
    devices: list[DeviceEntry]
    path: str

    def names(self) -> list[str]:
        return [d.name for d in self.devices]

    def by_name(self, name: str) -> DeviceEntry | None:
        for d in self.devices:
            if d.name == name:
                return d
        return None

    def by_driver(self, driver: str) -> list[DeviceEntry]:
        return [d for d in self.devices if d.driver == driver]


def _assert_no_inline_secrets(node: Any, trail: str = "") -> None:
    """Walk the parsed YAML and reject literal secret values.

    Keys that look like secrets are only allowed inside a ``refs`` block, and
    there their value must be an environment variable NAME, not a secret.
    """
    if isinstance(node, dict):
        in_refs = trail.endswith("refs")
        for key, value in node.items():
            where = "%s.%s" % (trail, key) if trail else str(key)
            lowered = str(key).lower()
            looks_secret = any(hint in lowered for hint in SECRET_KEY_HINTS)
            if looks_secret and not in_refs:
                raise InventoryError(
                    "inline secret not allowed at %s: move it to a 'refs' entry "
                    "naming an environment variable" % where
                )
            if in_refs:
                if not isinstance(value, str) or not ENV_NAME_RE.match(value):
                    raise InventoryError(
                        "refs value at %s must be an UPPER_CASE environment "
                        "variable name, got %r" % (where, value)
                    )
                continue
            _assert_no_inline_secrets(value, where)
    elif isinstance(node, list):
        for i, item in enumerate(node):
            _assert_no_inline_secrets(item, "%s[%d]" % (trail, i))


NO_INVENTORY_MSG = (
    "no inventory file found; copy config/inventory.example.yml to "
    "config/inventory.local.yml"
)


def inventory_path(path: str | os.PathLike[str] | None = None) -> Path | None:
    """Resolve which inventory file to use.

    Order: explicit argument, ``HARBOR_INVENTORY`` env var, inventory.local.yml,
    inventory.yml. Returns None if none of them exists. The example file is
    never picked automatically; pass it explicitly to load it.
    """
    if path:
        p = Path(path)
        return p if p.exists() else None
    env = os.environ.get("HARBOR_INVENTORY")
    if env:
        p = Path(env)
        return p if p.exists() else None
    for candidate in (LOCAL_FILE, SHARED_FILE):
        if candidate.exists():
            return candidate
    return None


def load_inventory(path: str | os.PathLike[str] | None = None) -> Inventory:
    explicit = path or os.environ.get("HARBOR_INVENTORY")
    if explicit:
        target = Path(explicit)
        if not target.exists():
            raise InventoryError("no inventory file found at %s" % target)
    else:
        found = inventory_path()
        if found is None:
            raise InventoryError(NO_INVENTORY_MSG)
        target = found
    try:
        raw = yaml.safe_load(target.read_text()) or {}
    except yaml.YAMLError as exc:
        raise InventoryError("could not parse %s: %s" % (target, exc)) from None
    if not isinstance(raw, dict):
        raise InventoryError("%s must contain a YAML mapping" % target)

    _assert_no_inline_secrets(raw)

    defaults = raw.get("defaults") or {}
    if not isinstance(defaults, dict):
        raise InventoryError("'defaults' must be a mapping")
    default_timeout = float(defaults.get("timeout", 3.0))

    entries_raw = raw.get("devices")
    if not isinstance(entries_raw, list) or not entries_raw:
        raise InventoryError("%s has no 'devices' list" % target)

    seen: set[str] = set()
    devices: list[DeviceEntry] = []
    for i, item in enumerate(entries_raw):
        if not isinstance(item, dict):
            raise InventoryError("devices[%d] must be a mapping" % i)
        name = item.get("name")
        host = item.get("host")
        if not name or not host:
            raise InventoryError("devices[%d] needs both 'name' and 'host'" % i)
        if name in seen:
            raise InventoryError("duplicate device name %r" % name)
        seen.add(name)
        refs = item.get("refs") or {}
        options = item.get("options") or {}
        if not isinstance(refs, dict):
            raise InventoryError("devices[%d].refs must be a mapping" % i)
        if not isinstance(options, dict):
            raise InventoryError("devices[%d].options must be a mapping" % i)
        devices.append(
            DeviceEntry(
                name=str(name),
                host=str(host),
                driver=str(item.get("driver", "icmp")),
                group=item.get("group"),
                site=item.get("site"),
                timeout=float(item.get("timeout", default_timeout)),
                options=dict(options),
                refs={str(k): str(v) for k, v in refs.items()},
            )
        )

    return Inventory(
        version=int(raw.get("version", 1)),
        devices=devices,
        path=str(target),
    )


def resolve_ref(env_name: str) -> str | None:
    """Return the secret held in ``env_name``, or None. Never logs the value."""
    return os.environ.get(env_name)


def missing_refs(inv: Inventory) -> dict[str, list[str]]:
    """Map device name -> env var names that are referenced but not set."""
    out: dict[str, list[str]] = {}
    for dev in inv.devices:
        absent = [env for env in dev.refs.values() if not os.environ.get(env)]
        if absent:
            out[dev.name] = absent
    return out
