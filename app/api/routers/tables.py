from fastapi import APIRouter, Depends
from fastapi.responses import Response

from app.api.capability_context import capability_context_for_user
from app.api.responses import v2_response as _v2_response
from app.api_schemas_v2 import ApiEnvelopeV2, DirectTxRequestV2, ResourceDeleteRequestV2
from app.auth import CurrentUser, get_current_v2_user
from app.gateway import CapabilityGateway
from app.services.excel_export_service_v2 import EXCEL_MIME_TYPE, ExcelExportError

router = APIRouter()


def _table_capabilities(
    current_user: CurrentUser,
    *,
    workspace_id: str | None = None,
    conversation_id: str | None = None,
):
    return CapabilityGateway(
        capability_context_for_user(
            current_user,
            workspace_id=workspace_id,
            conversation_id=conversation_id,
        ),
    ).tables


def _workspace_capabilities(
    current_user: CurrentUser,
    *,
    workspace_id: str | None = None,
    conversation_id: str | None = None,
):
    return CapabilityGateway(
        capability_context_for_user(
            current_user,
            workspace_id=workspace_id,
            conversation_id=conversation_id,
        ),
    ).workspaces

@router.get(
    "/api/v2/workspace/context",
    summary="Resolve V2 Workspace Context",
)
async def api_workspace_context_v2(
    workspaceId: str | None = None,
    conversationId: str | None = None,
    activeTableId: str | None = None,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    context = _workspace_capabilities(
        current_user,
        workspace_id=workspaceId,
        conversation_id=conversationId,
    ).resolve(
        active_table_id=activeTableId,
    )
    return {"code": 0, "message": "ok", "data": context}


@router.get(
    "/api/v2/workspaces",
    summary="List V2 Workspaces",
    response_model=ApiEnvelopeV2,
)
async def api_list_workspaces_v2(
    limit: int = 50,
    offset: int = 0,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = _workspace_capabilities(current_user).list_workspaces(
        limit=limit,
        offset=offset,
    )
    return {"code": 0, "message": "ok", "data": result}


@router.delete(
    "/api/v2/workspaces/{workspace_id}",
    summary="Permanently delete a workspace and its tables",
)
async def api_delete_workspace_v2(
    workspace_id: str,
    req: ResourceDeleteRequestV2,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = _workspace_capabilities(current_user).delete_workspace(
        workspace_id,
        confirmation_name=req.confirmation_name,
    )
    return {"code": 0, "message": "ok", "data": result}


@router.get(
    "/api/v2/tables",
    summary="List V2 Tables",
    response_model=ApiEnvelopeV2,
)
async def api_list_tables_v2(
    query: str | None = None,
    limit: int = 20,
    offset: int = 0,
    workspaceId: str | None = None,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = _table_capabilities(current_user, workspace_id=workspaceId).list_tables(
        query=query,
        limit=limit,
        offset=offset,
    )
    return _v2_response(result, ok_message="ok")


@router.post(
    "/api/v2/table/{table_id}/switch",
    summary="Switch active V2 table for a conversation",
    response_model=ApiEnvelopeV2,
)
async def api_switch_table_v2(
    table_id: str,
    workspaceId: str | None = None,
    conversationId: str | None = None,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = _table_capabilities(
        current_user,
        workspace_id=workspaceId,
        conversation_id=conversationId,
    ).switch_table(
        table_id,
    )
    return _v2_response(result, ok_message="ok")


@router.delete(
    "/api/v2/table/{table_id}",
    summary="Permanently delete a V2 table",
)
async def api_delete_table_v2(
    table_id: str,
    req: ResourceDeleteRequestV2,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = _table_capabilities(
        current_user,
        workspace_id=req.workspace_id,
        conversation_id=req.conversation_id,
    ).delete_table(
        table_id,
        confirmation_name=req.confirmation_name,
    )
    return _v2_response(result, ok_message="ok")


@router.get(
    "/api/v2/table/{table_id}",
    summary="Get V2 Table",
    response_model=ApiEnvelopeV2,
)
async def api_get_table_v2(
    table_id: str,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = _table_capabilities(current_user).get_table(table_id)
    return _v2_response(result, ok_message="ok")


@router.get(
    "/api/v2/table/{table_id}/version",
    summary="Get V2 Table Version",
    response_model=ApiEnvelopeV2,
    response_model_exclude_none=True,
)
async def api_get_table_version_v2(
    table_id: str,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = _table_capabilities(current_user).get_table_version(table_id)
    return _v2_response(result, ok_message="ok")


@router.get(
    "/api/v2/table/{table_id}/history",
    summary="Get V2 Table History",
    response_model=ApiEnvelopeV2,
)
async def api_get_table_history_v2(
    table_id: str,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = _table_capabilities(current_user).get_history(table_id)
    return _v2_response(result, ok_message="ok")


@router.get(
    "/api/v2/table/{table_id}/export.xlsx",
    summary="Export V2 Table as Excel",
    response_class=Response,
    responses={
        200: {"content": {EXCEL_MIME_TYPE: {}}},
        403: {"description": "Export is limited to owners and editors"},
        404: {"description": "Table not found"},
        422: {"description": "Table cannot be exported synchronously"},
    },
)
async def api_export_table_xlsx_v2(
    table_id: str,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    if current_user.auth_kind == "guest":
        raise ExcelExportError(
            "guest_restricted",
            "访客体验暂不开放 Excel 导出，请注册后使用",
            status_code=403,
        )
    artifact = _table_capabilities(current_user).export_xlsx(table_id)
    return Response(
        content=artifact.content,
        media_type=EXCEL_MIME_TYPE,
        headers={
            "Content-Disposition": artifact.content_disposition,
            "X-AITable-Source-Version": str(artifact.source_version),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/api/v2/table/{table_id}/preview/summary",
    summary="Get V2 Table Preview Summary",
    response_model=ApiEnvelopeV2,
)
def api_get_table_preview_summary_v2(
    table_id: str,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = _table_capabilities(current_user).get_preview_summary(table_id)
    return _v2_response(result, ok_message="ok")


@router.get(
    "/api/v2/table/{table_id}/preview",
    summary="Get V2 Table Preview Window",
    response_model=ApiEnvelopeV2,
)
def api_get_table_preview_window_v2(
    table_id: str,
    startRow: int = 0,
    endRow: int = 19,
    startCol: int = 0,
    endCol: int = 7,
    includeRaw: bool = False,
    includeStyle: bool = False,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = _table_capabilities(current_user).get_preview_window(
        table_id,
        start_row=startRow,
        end_row=endRow,
        start_col=startCol,
        end_col=endCol,
        include_raw=includeRaw,
        include_style=includeStyle,
    )
    return _v2_response(result, ok_message="ok")


@router.post(
    "/api/v2/table/{table_id}/preview-tx",
    summary="Preview V2 Transaction Without Persisting",
    response_model=ApiEnvelopeV2,
)
async def api_preview_table_tx_v2(
    table_id: str,
    req: DirectTxRequestV2,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    if not table_id:
        return {"code": 1, "message": "table_id cannot be empty", "data": None}

    if req.ops is None:
        return {"code": 1, "message": "ops cannot be empty", "data": None}

    result = _table_capabilities(current_user).preview_transaction(
        table_id,
        ops=req.ops,
        tx_id=req.id,
        base_version=req.base_version,
        read_set=req.read_set,
        meta=req.meta,
    )
    return _v2_response(result, ok_message="ok")
