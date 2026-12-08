"""WinBox helper regression: it must copy host:8291, never the native API port.

WinBox talks the native RouterOS API on its own port, 8291. That is unrelated to
the REST API port the console uses (443/80) and to the native API port the server
opens (8729/8728), so the helper must always use 8291 and never 8728 or 8729.
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
LIST_JS = REPO / "backend" / "static" / "mikrotik-list.js"


def _winbox_for_source() -> str:
    """The body of the winboxFor function, as written in the file."""
    text = LIST_JS.read_text()
    match = re.search(r"function winboxFor\(r\) \{(.*?)\n  \}", text, re.S)
    assert match, "winboxFor(r) not found in mikrotik-list.js"
    return match.group(1)


def test_winbox_helper_uses_8291():
    body = _winbox_for_source()
    assert "8291" in body, "WinBox must copy host:8291"


def test_winbox_helper_never_uses_native_api_ports():
    body = _winbox_for_source()
    assert "8728" not in body, "WinBox must never use the plaintext native API port 8728"
    assert "8729" not in body, "WinBox must never use the TLS native API port 8729"


def test_winbox_helper_ignores_transport_flags():
    # The helper must not branch on use_tls to pick a port; it is always 8291.
    body = _winbox_for_source()
    assert "use_tls" not in body, "WinBox port must not depend on the router's TLS flag"


@pytest.mark.skipif(sys.platform == "win32", reason="node --check runs on the storage server")
def test_winbox_js_parses():
    node = shutil.which("node") or shutil.which("nodejs")
    if not node:
        pytest.skip("node not found on this host")
    result = subprocess.run(
        [node, "--check", str(LIST_JS)],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
