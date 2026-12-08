"""Structured 'this needs something from you' responses.

Every action that cannot run yet answers HTTP 409 with a detail object that
the UI renders as a prompt, instead of a bare error string.
"""
from fastapi import HTTPException

SETUP_REQUIRED = "setup_required"      # the operator can fix it in Device setup
READ_ONLY = "read_only"                # by design: this console never writes to devices
NEEDS_CONNECTION = "needs_connection"  # needs an external system this build has no connector for

CODES = (SETUP_REQUIRED, READ_ONLY, NEEDS_CONNECTION)


def action_blocked(code, feature, message, next_step, **extra):
    """Build the HTTPException for an action that cannot run yet."""
    if code not in CODES:
        raise ValueError("unknown code: %r" % (code,))
    detail = {"code": code, "feature": feature, "message": message, "next_step": next_step}
    detail.update(extra)
    return HTTPException(status_code=409, detail=detail)
