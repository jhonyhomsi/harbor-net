from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.errors import NEEDS_CONNECTION, READ_ONLY, action_blocked
from app.services import approvals as approval_svc
from app.services import vouchers as voucher_svc

router = APIRouter(prefix="/api", tags=["approvals"])


class VoucherCreate(BaseModel):
    count: int = 1
    duration_minutes: int = 60
    device_limit: int = 1


@router.get("/approvals")
def list_approvals(status: Optional[str] = None):
    return approval_svc.list_approvals(status)


@router.get("/approvals/{approval_id}")
def get_approval(approval_id: int):
    row = approval_svc.get_approval(approval_id)
    if row is None:
        raise HTTPException(status_code=404, detail="approval not found")
    return row


@router.post("/approvals/{approval_id}/approve")
def approve(approval_id: int):
    if approval_svc.get_approval(approval_id) is None:
        raise HTTPException(status_code=404, detail="approval not found")
    try:
        return approval_svc.transition(approval_id, "approved")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/approvals/{approval_id}/reject")
def reject(approval_id: int):
    if approval_svc.get_approval(approval_id) is None:
        raise HTTPException(status_code=404, detail="approval not found")
    try:
        return approval_svc.transition(approval_id, "rejected")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/approvals/{approval_id}/apply")
def apply(approval_id: int):
    """Never sends anything to a device: answers with what to run by hand."""
    row = approval_svc.get_approval(approval_id)
    if row is None:
        raise HTTPException(status_code=404, detail="approval not found")
    if row["status"] != "approved":
        raise HTTPException(
            status_code=409,
            detail=f"cannot apply: status is {row['status']}, must be approved",
        )
    plan = approval_svc.manual_apply_details(row)
    raise action_blocked(
        READ_ONLY,
        "apply",
        "This console never writes to a device, so the change was not sent.",
        f"Run the approved command on {plan['device']} yourself, "
        "then keep this record as the audit trail.",
        **plan,
    )


@router.get("/vouchers")
def list_vouchers(status: Optional[str] = None):
    return voucher_svc.list_vouchers(status)


@router.post("/vouchers")
def create_vouchers(body: Optional[VoucherCreate] = None):
    raise action_blocked(
        NEEDS_CONNECTION,
        "vouchers",
        "Guest vouchers need a connection to the Wi-Fi controller.",
        "This build has no controller connector, so no codes are issued.",
    )


@router.post("/vouchers/{code}/revoke")
def revoke_voucher(code: str):
    if voucher_svc.get_voucher(code) is None:
        raise HTTPException(status_code=404, detail="voucher not found")
    raise action_blocked(
        NEEDS_CONNECTION,
        "vouchers",
        "Revoking a voucher needs a connection to the Wi-Fi controller.",
        "This build has no controller connector, so the voucher was left unchanged.",
    )
