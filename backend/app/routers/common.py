"""Helpers shared by routers."""

from fastapi import Request, status
from fastapi.responses import JSONResponse

from app.models.approval import Approval
from app.schemas.approval import ApprovalPending

# OpenAPI documentation of the 202 answer given to agents on sensitive routes.
PENDING_APPROVAL_RESPONSE = {
    status.HTTP_202_ACCEPTED: {
        "model": ApprovalPending,
        "description": "Agent caller: nothing executed, a human approval is pending",
    }
}


def pending_approval_response(request: Request, approval: Approval) -> JSONResponse:
    """202 + approval id; also tags the request so its `agent_actions` row links the approval."""
    request.state.approval_id = approval.id
    body = ApprovalPending(approval_id=approval.id).model_dump()
    return JSONResponse(body, status_code=status.HTTP_202_ACCEPTED)
