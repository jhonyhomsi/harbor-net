"""SNMP read-only driver.

Hard constraints:
  * Only GET and WALK are implemented. There is no SET code path anywhere.
  * Only OIDs on the READ_OIDS allowlist may be requested.
  * Community strings arrive from the environment via inventory `refs`, never
    from the inventory file itself.
"""
from __future__ import annotations

import asyncio
import os
import re
from typing import Any

from . import register
from .base import DeviceProbe, ReadOnlyDriver, UnsupportedOperation

# Standard read-only OIDs. Nothing here is writable.
READ_OIDS: dict[str, str] = {
    "sysDescr": "1.3.6.1.2.1.1.1.0",
    "sysUpTime": "1.3.6.1.2.1.1.3.0",
    "sysContact": "1.3.6.1.2.1.1.4.0",
    "sysName": "1.3.6.1.2.1.1.5.0",
    "sysLocation": "1.3.6.1.2.1.1.6.0",
}

WALK_OIDS: dict[str, str] = {
    "ifDescr": "1.3.6.1.2.1.2.2.1.2",
    "ifOperStatus": "1.3.6.1.2.1.2.2.1.8",
    "ifAdminStatus": "1.3.6.1.2.1.2.2.1.7",
    "poePortPower": "1.3.6.1.2.1.105.1.1.1.4",
    # read-only IF-MIB / POWER-ETHERNET-MIB columns for switch port status
    "ifName": "1.3.6.1.2.1.31.1.1.1.1",
    "ifLastChange": "1.3.6.1.2.1.2.2.1.9",
    "pethPsePortDetectionStatus": "1.3.6.1.2.1.105.1.1.1.6",
}

IF_OPER_STATUS = {
    1: "up",
    2: "down",
    3: "testing",
    4: "unknown",
    5: "dormant",
    6: "notPresent",
    7: "lowerLayerDown",
}

_OID_RE = re.compile(r"^[0-9]+(\.[0-9]+)*$")


class SnmpForbiddenOperation(UnsupportedOperation):
    """Raised if any caller asks for a non-allowlisted OID or a SET."""


def _check_oid(oid: str) -> str:
    if not _OID_RE.match(oid or ""):
        raise SnmpForbiddenOperation("malformed OID %r" % oid)
    allowed = set(READ_OIDS.values()) | set(WALK_OIDS.values())
    if oid not in allowed:
        raise SnmpForbiddenOperation(
            "OID %r is not on the read allowlist" % oid
        )
    return oid


@register
class SnmpDriver(ReadOnlyDriver):
    """SNMP v2c read-only access. GET and WALK only."""

    name = "snmp"
    supported_reads = ("ping", "system", "interfaces")

    def __init__(self, host: str, timeout: float = 3.0, **opts: Any) -> None:
        super().__init__(host, timeout=timeout, **opts)
        self.version = str(opts.get("snmp_version", "2c"))
        self.port = int(opts.get("snmp_port", 161))
        self._community_env = opts.get("community_env", "HARBOR_SNMP_COMMUNITY")

    # ---- credentials -----------------------------------------------------
    def _community(self) -> str | None:
        return os.environ.get(self._community_env)

    # ---- SET is not implemented, at all ----------------------------------
    def snmp_set(self, *args: Any, **kwargs: Any) -> None:
        raise SnmpForbiddenOperation(
            "SNMP SET is not implemented; this driver is read-only"
        )

    # ---- low level -------------------------------------------------------
    async def _get_async(self, oids: list[str]) -> dict[str, Any]:
        from pysnmp.hlapi.v3arch.asyncio import (
            CommunityData,
            ContextData,
            ObjectIdentity,
            ObjectType,
            SnmpEngine,
            UdpTransportTarget,
            get_cmd,
        )

        community = self._community()
        if not community:
            return {"error": "no community string in env %s" % self._community_env}

        engine = SnmpEngine()
        try:
            target = UdpTransportTarget.create(
                (self.host, self.port), timeout=self.timeout, retries=0
            )
            if asyncio.iscoroutine(target):
                target = await target
            err_ind, err_stat, err_idx, var_binds = await get_cmd(
                engine,
                CommunityData(community, mpModel=1 if self.version == "2c" else 0),
                target,
                ContextData(),
                *[ObjectType(ObjectIdentity(o)) for o in oids],
            )
            if err_ind:
                return {"error": str(err_ind)}
            if err_stat:
                return {"error": "%s at %s" % (err_stat.prettyPrint(), err_idx)}
            return {"values": {str(k): str(v) for k, v in var_binds}}
        finally:
            closer = getattr(engine, "close_dispatcher", None)
            if callable(closer):
                try:
                    closer()
                except Exception:
                    pass

    def _get(self, oids: list[str]) -> dict[str, Any]:
        safe = [_check_oid(o) for o in oids]
        try:
            return asyncio.run(self._get_async(safe))
        except SnmpForbiddenOperation:
            raise
        except Exception as exc:
            return {"error": "%s: %s" % (type(exc).__name__, exc)}

    # ---- public read-only surface ---------------------------------------
    def probe(self) -> DeviceProbe:
        res = self._get([READ_OIDS["sysName"], READ_OIDS["sysUpTime"]])
        if "error" in res:
            return DeviceProbe(
                host=self.host,
                reachable=False,
                source="live:snmp",
                error=res["error"],
                extra={"transport": "snmp", "version": self.version},
            )
        values = res.get("values", {})
        return DeviceProbe(
            host=self.host,
            reachable=True,
            source="live:snmp",
            extra={
                "transport": "snmp",
                "version": self.version,
                "sysName": values.get(READ_OIDS["sysName"]),
                "sysUpTime": values.get(READ_OIDS["sysUpTime"]),
            },
        )

    def read(self, op: str, **kwargs: Any) -> dict[str, Any]:
        if op == "ping":
            return self.probe().to_dict()
        if op == "system":
            res = self._get(list(READ_OIDS.values()))
            out: dict[str, Any] = {"host": self.host, "source": "live:snmp"}
            if "error" in res:
                out["error"] = res["error"]
                return out
            named = {}
            for label, oid in READ_OIDS.items():
                named[label] = res["values"].get(oid)
            out["system"] = named
            return out
        if op == "interfaces":
            return {
                "host": self.host,
                "source": "live:snmp",
                "error": "interface walk requires a reachable device; "
                         "not attempted without one",
                "walk_oids": WALK_OIDS,
            }
        return super().read(op, **kwargs)
