"""SSH driver restricted to read-only show-commands.

Safety model, in order of application:
  1. The command must match an entry on ALLOWED_PATTERNS (anchored regex).
  2. The command must not contain any DENY token (config, write, reload, ...).
  3. Shell metacharacters that could chain a second command are rejected.
Validation happens before any socket is opened, so a forbidden command can
never reach a device even if credentials are present.
"""
from __future__ import annotations

import os
import re
from typing import Any

from . import register
from .base import (
    DeviceProbe,
    DriverAuthError,
    DriverTimeout,
    DriverUnreachable,
    ReadOnlyDriver,
    UnsupportedOperation,
)

# Anchored patterns for commands that only READ state.
ALLOWED_PATTERNS: tuple[str, ...] = (
    r"show version",
    r"show clock",
    r"show inventory",
    r"show interfaces?(\s+status|\s+brief|\s+description)?",
    r"show interfaces?\s+\S+",
    r"show ip interface brief",
    r"show ip route",
    r"show ip arp",
    r"show mac address-table",
    r"show vlan(\s+brief)?",
    r"show spanning-tree(\s+\S+)?",
    r"show cdp neighbors(\s+detail)?",
    r"show lldp neighbors(\s+detail)?",
    r"show power inline(\s+\S+)?",
    r"show environment(\s+\S+)?",
    r"show logging",
    r"show processes cpu(\s+\S+)?",
    r"show memory statistics",
    r"display version",
    r"display interface(\s+\S+)?",
    r"display vlan(\s+\S+)?",
    r"display poe(\s+\S+)?",
)

# Tokens that must never appear anywhere in a command.
DENY_TOKENS: tuple[str, ...] = (
    "configure",
    "config t",
    "conf t",
    "write",
    "copy",
    "erase",
    "delete",
    "format",
    "reload",
    "reboot",
    "shutdown",
    "no shutdown",
    "set ",
    "clear ",
    "debug",
    "undebug",
    "archive",
    "tclsh",
    "boot",
    "license",
    "username",
    "enable secret",
    "enable password",
    "crypto",
    "factory-reset",
    "reset",
    "running-config",
    "startup-config",
    "upgrade",
    "install",
)

# Characters that could chain or redirect into a second command.
UNSAFE_CHARS = set(";|&$`><\n\r")

_ALLOW_RE = re.compile(
    r"^(?:%s)\s*$" % "|".join("(?:%s)" % p for p in ALLOWED_PATTERNS),
    re.IGNORECASE,
)


class CommandNotAllowed(UnsupportedOperation):
    """Raised when a command is not a permitted read-only show command."""


def validate_command(command: str) -> str:
    """Return the command if it is read-only, else raise CommandNotAllowed."""
    if not isinstance(command, str) or not command.strip():
        raise CommandNotAllowed("empty command")
    cmd = " ".join(command.strip().split())
    bad = UNSAFE_CHARS.intersection(cmd)
    if bad:
        raise CommandNotAllowed(
            "command contains unsafe characters: %s" % sorted(bad)
        )
    lowered = cmd.lower()
    for token in DENY_TOKENS:
        if token in lowered:
            raise CommandNotAllowed(
                "command contains forbidden token %r" % token.strip()
            )
    if not _ALLOW_RE.match(lowered):
        raise CommandNotAllowed(
            "command %r is not on the read-only allowlist" % cmd
        )
    return cmd


@register
class SshDriver(ReadOnlyDriver):
    """Runs allowlisted show-commands over SSH. Cannot enter config mode."""

    name = "ssh"
    supported_reads = ("ping", "version", "interfaces", "command")

    def __init__(self, host: str, timeout: float = 8.0, **opts: Any) -> None:
        super().__init__(host, timeout=timeout, **opts)
        self.device_type = str(opts.get("device_type", "cisco_ios"))
        self.port = int(opts.get("ssh_port", 22))
        self._user_env = opts.get("username_env", "HARBOR_SSH_USER")
        self._pass_env = opts.get("password_env", "HARBOR_SSH_PASS")

    def _credentials(self) -> tuple[str | None, str | None]:
        return os.environ.get(self._user_env), os.environ.get(self._pass_env)

    def _connect_kwargs(self) -> dict[str, Any]:
        user, password = self._credentials()
        return {
            "device_type": self.device_type,
            "host": self.host,
            "port": self.port,
            "username": user,
            "password": password,
            "conn_timeout": self.timeout,
            "timeout": self.timeout,
            "fast_cli": False,
        }

    def run_show(self, command: str) -> dict[str, Any]:
        """Validate, connect, run one show-command, disconnect."""
        cmd = validate_command(command)  # raises before any socket opens
        user, password = self._credentials()
        if not user or not password:
            return {
                "host": self.host,
                "command": cmd,
                "source": "live:ssh",
                "error": "missing credentials in env %s / %s"
                % (self._user_env, self._pass_env),
            }
        try:
            from netmiko import ConnectHandler
            from netmiko.exceptions import (
                NetmikoAuthenticationException,
                NetmikoTimeoutException,
            )
        except Exception as exc:
            return {
                "host": self.host,
                "command": cmd,
                "source": "live:ssh",
                "error": "netmiko unavailable: %s" % exc,
            }

        conn = None
        try:
            conn = ConnectHandler(**self._connect_kwargs())
            output = conn.send_command(cmd, read_timeout=self.timeout)
            return {
                "host": self.host,
                "command": cmd,
                "source": "live:ssh",
                "output": output,
            }
        except NetmikoTimeoutException as exc:
            return {"host": self.host, "command": cmd, "source": "live:ssh",
                    "error": "timeout: %s" % exc}
        except NetmikoAuthenticationException as exc:
            return {"host": self.host, "command": cmd, "source": "live:ssh",
                    "error": "auth failed: %s" % exc}
        except Exception as exc:
            return {"host": self.host, "command": cmd, "source": "live:ssh",
                    "error": "%s: %s" % (type(exc).__name__, exc)}
        finally:
            if conn is not None:
                try:
                    conn.disconnect()
                except Exception:
                    pass

    def probe(self) -> DeviceProbe:
        res = self.run_show("show clock")
        if "error" in res:
            return DeviceProbe(
                host=self.host,
                reachable=False,
                source="live:ssh",
                error=res["error"],
                extra={"transport": "ssh", "device_type": self.device_type},
            )
        return DeviceProbe(
            host=self.host,
            reachable=True,
            source="live:ssh",
            extra={
                "transport": "ssh",
                "device_type": self.device_type,
                "clock": (res.get("output") or "").strip()[:120],
            },
        )

    def read(self, op: str, **kwargs: Any) -> dict[str, Any]:
        if op == "ping":
            return self.probe().to_dict()
        if op == "version":
            return self.run_show("show version")
        if op == "interfaces":
            return self.run_show("show interfaces status")
        if op == "command":
            return self.run_show(kwargs.get("command", ""))
        return super().read(op, **kwargs)
