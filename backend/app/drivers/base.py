"""Read-only device driver interface for Harbor Net.

Every driver in this package is read-only by construction: the base class
implements ``write()`` as a hard failure and no live-config path exists.
"""
from __future__ import annotations

import abc
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DriverError(Exception):
    """Base class for all driver failures."""


class DriverTimeout(DriverError):
    """The device did not answer within the timeout."""


class DriverUnreachable(DriverError):
    """The device could not be contacted at all."""


class DriverAuthError(DriverError):
    """Credentials were rejected by the device."""


class DriverWriteForbidden(DriverError):
    """Raised whenever any code path attempts to change device config."""


class UnsupportedOperation(DriverError):
    """The driver does not implement the requested read operation."""


@dataclass
class DeviceProbe:
    """Result of one read-only reachability check."""

    host: str
    reachable: bool
    source: str
    polled_at: str = field(default_factory=utc_now_iso)
    latency_ms: float | None = None
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ReadOnlyDriver(abc.ABC):
    """Common contract for every Harbor Net device driver."""

    name: str = "base"
    supported_reads: tuple[str, ...] = ()

    def __init__(self, host: str, timeout: float = 3.0, **opts: Any) -> None:
        self.host = host
        self.timeout = float(timeout)
        self.opts = opts

    @abc.abstractmethod
    def probe(self) -> DeviceProbe:
        """Return reachability for ``self.host``. Implementations must not raise."""

    def read(self, op: str, **kwargs: Any) -> dict[str, Any]:
        raise UnsupportedOperation(
            "%s driver has no read op %r" % (self.name, op)
        )

    # ---- write path: permanently disabled -------------------------------
    def write(self, *args: Any, **kwargs: Any) -> None:
        raise DriverWriteForbidden(
            "%s driver is read-only; config writes are not implemented" % self.name
        )

    configure = write
    set_config = write
    apply_config = write

    def __repr__(self) -> str:
        return "<%s host=%r timeout=%s>" % (type(self).__name__, self.host, self.timeout)


class NullDriver(ReadOnlyDriver):
    """Placeholder for inventory entries with no usable transport."""

    name = "null"

    def probe(self) -> DeviceProbe:
        return DeviceProbe(
            host=self.host,
            reachable=False,
            source="null",
            error="no driver configured for this device",
        )
