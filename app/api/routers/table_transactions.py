import os

from fastapi import APIRouter, Depends, HTTPException

from app.api.capability_context import capability_context_for_user
from app.api.responses import v2_response as _v2_response
from app.api_schemas_v2 import ApiEnvelopeV2, DirectTxRequestV2, UndoRequestV2
from app.auth import CurrentUser, get_current_v2_user
from app.gateway import CapabilityGateway

router = APIRouter()


def _table_capabilities(current_user: CurrentUser):
    return CapabilityGateway(capability_context_for_user(current_user)).tables


def _require_direct_write_access(current_user: CurrentUser) -> None:
    mode = (os.getenv("TABLE_V2_DIRECT_WRITE_MODE") or "debug_only").strip().lower()
    if mode == "enabled":
        return
    if mode == "debug_only" and current_user.auth_type in {"debug", "off"}:
        return
    raise HTTPException(
        status_code=403,
        detail=(
            "Direct transaction writes are disabled for this identity. "
            "Create and approve a ChangeSet instead."
        ),
    )


@router.get(
    "/api/v2/table/{table_id}/replay",
    summary="Replay V2 Table From History",
    response_model=ApiEnvelopeV2,
)
async def api_replay_table_v2(
    table_id: str,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = _table_capabilities(current_user).replay(table_id)
    return _v2_response(result, ok_message="ok")


@router.post(
    "/api/v2/table/{table_id}/tx",
    summary="Apply V2 Transaction",
    response_model=ApiEnvelopeV2,
)
async def api_apply_table_tx_v2(
    table_id: str,
    req: DirectTxRequestV2,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    _require_direct_write_access(current_user)
    if not table_id:
        return {"code": 1, "message": "table_id 不能为空", "data": None}

    if req.ops is None:
        return {"code": 1, "message": "ops 不能为空", "data": None}

    result = _table_capabilities(current_user).apply_transaction(
        table_id,
        ops=req.ops,
        tx_id=req.id,
        base_version=req.base_version,
        read_set=req.read_set,
        meta=req.meta,
        preview_id=req.preview_id,
    )
    return _v2_response(result)


@router.post(
    "/api/v2/table/{table_id}/undo",
    summary="Undo V2 Transaction",
    response_model=ApiEnvelopeV2,
)
async def api_undo_table_tx_v2(
    table_id: str,
    req: UndoRequestV2,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    _require_direct_write_access(current_user)
    result = _table_capabilities(current_user).undo(
        table_id,
        tx_id=req.id,
    )
    return _v2_response(result)
