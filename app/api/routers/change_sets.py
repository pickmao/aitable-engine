from fastapi import APIRouter, Depends

from app.api.capability_context import capability_context_for_user
from app.api.responses import v2_response as _v2_response
from app.api_schemas_v2 import (
    ApiEnvelopeV2,
    ChangeSetApprovalRequestV2,
    ChangeSetCommitRequestV2,
    ChangeSetCreateRequestV2,
    UndoChangeSetCreateRequestV2,
)
from app.auth import CurrentUser, get_current_v2_user
from app.gateway import CapabilityGateway
from app.services.table_preview_service_v2 import discard_preview_v2, get_preview_page_v2

router = APIRouter()


def _change_set_capabilities(current_user: CurrentUser):
    return CapabilityGateway(capability_context_for_user(current_user)).change_sets

@router.post(
    "/api/v2/table/{table_id}/change-sets",
    summary="Create a V2 ChangeSet With Dry-Run Preview",
    response_model=ApiEnvelopeV2,
)
async def api_create_change_set_v2(
    table_id: str,
    req: ChangeSetCreateRequestV2,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    if not table_id:
        return {"code": 1, "message": "table_id cannot be empty", "data": None}
    if req.ops is None:
        return {"code": 1, "message": "ops cannot be empty", "data": None}
    result = _change_set_capabilities(current_user).create(
        table_id,
        ops=req.ops,
        user_intent=req.user_intent,
        approval_mode=req.approval_mode,
        change_set_id=req.id,
        tx_id=req.tx_id,
        base_version=req.base_version,
        read_set=req.read_set,
        preconditions=req.preconditions,
        meta=req.meta,
        preview_id=req.preview_id,
    )
    return _v2_response(result, ok_message="ok")


@router.post(
    "/api/v2/table/{table_id}/change-sets/undo",
    summary="Create a reviewable Undo ChangeSet",
    response_model=ApiEnvelopeV2,
)
async def api_create_undo_change_set_v2(
    table_id: str,
    req: UndoChangeSetCreateRequestV2,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = _change_set_capabilities(current_user).create_undo(
        table_id,
        approval_mode=req.approval_mode,
        change_set_id=req.id,
        tx_id=req.tx_id,
        meta=req.meta,
        target_transaction_id=req.target_transaction_id,
    )
    return _v2_response(result, ok_message="ok")


@router.post("/api/v2/table/{table_id}/change-sets/redo", summary="Create a reviewable Redo ChangeSet", response_model=ApiEnvelopeV2)
async def api_create_redo_change_set_v2(table_id: str, req: UndoChangeSetCreateRequestV2,
    current_user: CurrentUser = Depends(get_current_v2_user)):
    result = _change_set_capabilities(current_user).create_redo(table_id,
        approval_mode=req.approval_mode, change_set_id=req.id, tx_id=req.tx_id,
        meta=req.meta, target_transaction_id=req.target_transaction_id)
    return _v2_response(result, ok_message="ok")


@router.get(
    "/api/v2/table/{table_id}/change-sets",
    summary="List V2 ChangeSets For A Table",
    response_model=ApiEnvelopeV2,
)
async def api_list_change_sets_v2(
    table_id: str,
    limit: int = 50,
    offset: int = 0,
    status: str | None = None,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = _change_set_capabilities(current_user).list(
        table_id,
        limit=limit,
        offset=offset,
        status=status,
    )
    return _v2_response(result, ok_message="ok")


@router.get(
    "/api/v2/change-sets/{change_set_id}",
    summary="Get V2 ChangeSet",
    response_model=ApiEnvelopeV2,
)
async def api_get_change_set_v2(
    change_set_id: str,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = _change_set_capabilities(current_user).get(change_set_id)
    return _v2_response(result, ok_message="ok")


@router.post(
    "/api/v2/change-sets/{change_set_id}/review",
    summary="Approve Or Reject A V2 ChangeSet",
    response_model=ApiEnvelopeV2,
)
async def api_review_change_set_v2(
    change_set_id: str,
    req: ChangeSetApprovalRequestV2,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = _change_set_capabilities(current_user).review(
        change_set_id,
        action=req.action,
        reviewer_type=req.reviewer_type,
        reviewer_id=req.reviewer_id,
        reason=req.reason,
        commit_after_approval=req.commit_after_approval,
    )
    return _v2_response(result, ok_message="ok")


@router.post(
    "/api/v2/change-sets/{change_set_id}/commit",
    summary="Commit An Approved V2 ChangeSet",
    response_model=ApiEnvelopeV2,
)
async def api_commit_change_set_v2(
    change_set_id: str,
    req: ChangeSetCommitRequestV2,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = _change_set_capabilities(current_user).commit(
        change_set_id,
        tx_id=req.tx_id,
    )
    return _v2_response(result, ok_message="ok")


@router.get(
    "/api/v2/preview/{preview_id}/tables/{table_id}",
    summary="Page through a V2 transaction preview diff",
    response_model=ApiEnvelopeV2,
)
async def api_get_preview_page_v2(
    preview_id: str,
    table_id: str,
    offset: int = 0,
    limit: int = 50,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = get_preview_page_v2(
        preview_id,
        table_id,
        actor_user_id=current_user.user_id,
        offset=offset,
        limit=limit,
    )
    return _v2_response(result, ok_message="ok")


@router.delete(
    "/api/v2/preview/{preview_id}",
    summary="Discard a V2 transaction preview",
    response_model=ApiEnvelopeV2,
)
async def api_discard_preview_v2(
    preview_id: str,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = discard_preview_v2(
        preview_id,
        actor_user_id=current_user.user_id,
    )
    return _v2_response(result, ok_message="ok")
