"""Harbor Net read-only device drivers."""
from __future__ import annotations

from .base import (
    DeviceProbe,
    DriverAuthError,
    DriverError,
    DriverTimeout,
    DriverUnreachable,
    DriverWriteForbidden,
    NullDriver,
    ReadOnlyDriver,
    UnsupportedOperation,
    utc_now_iso,
)

REGISTRY: dict[str, type[ReadOnlyDriver]] = {NullDriver.name: NullDriver}


def register(cls: type[ReadOnlyDriver]) -> type[ReadOnlyDriver]:
    """Class decorator: add a driver to the registry under its ``name``."""
    REGISTRY[cls.name] = cls
    return cls


def get_driver(name: str) -> type[ReadOnlyDriver]:
    try:
        return REGISTRY[name]
    except KeyError:
        raise DriverError(
            "unknown driver %r; known: %s" % (name, sorted(REGISTRY))
        ) from None


def available() -> list[str]:
    return sorted(REGISTRY)


__all__ = [
    "DeviceProbe",
    "DriverAuthError",
    "DriverError",
    "DriverTimeout",
    "DriverUnreachable",
    "DriverWriteForbidden",
    "NullDriver",
    "ReadOnlyDriver",
    "UnsupportedOperation",
    "REGISTRY",
    "available",
    "get_driver",
    "register",
    "utc_now_iso",
]

# importing a driver module registers it in REGISTRY
from . import icmp as _icmp  # noqa: E402,F401
from . import snmp as _snmp  # noqa: E402,F401
from . import ssh as _ssh  # noqa: E402,F401
