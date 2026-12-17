import os

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.api.capability_context import capability_context_for_user
from app.api.responses import v2_response as _v2_response
from app.api_schemas_v2 import ApiEnvelopeV2, V2BootstrapRequest
from app.auth import CurrentUser, get_current_v2_user
from app.gateway import CapabilityGateway
from app.services.excel_import_audit_service_v2 import (
    ExcelImportAuditQueryError,
    list_excel_import_audit_events_v2,
    record_excel_import_audit_event_v2,
)
from app.services.excel_import_governance_v2 import (
    approve_excel_import_plan_v2,
    ensure_direct_excel_import_allowed_v2,
    get_excel_import_plan_v2,
    preflight_excel_import_v2,
    publish_excel_import_plan_v2,
)
from app.services.excel_import_service_v2 import (
    import_excel_table_v2,
    import_excel_workbook_v2,
    preview_excel_table_import_v2,
)
from app.services.table_store_provider_v2 import get_table_store_v2

router = APIRouter()


class ExcelImportPlanActionRequest(BaseModel):
    planVersion: int
    warningsAcknowledged: bool = False
    sheetSelectionConfirmed: bool = False


class ExcelImportPlanApprovalRequest(BaseModel):
    planVersion: int

@router.post(
    "/api/v2/table/bootstrap",
    summary="Bootstrap V2 Table",
    response_model=ApiEnvelopeV2,
)
async def api_bootstrap_table_v2(
    req: V2BootstrapRequest,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    direct_write_mode = (
        os.getenv("TABLE_V2_DIRECT_WRITE_MODE") or "debug_only"
    ).strip().lower()
    can_replace_existing = direct_write_mode == "enabled" or (
        direct_write_mode == "debug_only"
        and current_user.auth_type in {"debug", "off"}
    )
    if (
        req.table_id
        and get_table_store_v2().get_table_metadata(req.table_id) is not None
        and not can_replace_existing
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "Bootstrap cannot replace an existing table for this identity. "
                "Submit table changes through a ChangeSet instead."
            ),
        )
    result = CapabilityGateway(
        capability_context_for_user(current_user, workspace_id=req.workspace_id),
    ).tables.bootstrap(
        table=req.table,
        source_table_id=req.source_table_id,
        table_id=req.table_id,
        access_control=req.access_control,
    )
    return _v2_response(result)


@router.post(
    "/api/v2/table/import/excel",
    summary="Import Excel as V2 Table",
)
async def api_import_excel_table_v2(
    file: UploadFile = File(...),
    workspaceId: str | None = Form(default=None),
    tableName: str | None = Form(default=None),
    sheetName: str | None = Form(default=None),
    headerRow: int | None = Form(default=None),
    startRow: int | None = Form(default=None),
    endRow: int | None = Form(default=None),
    startCol: int | None = Form(default=None),
    endCol: int | None = Form(default=None),
    skipRows: int | None = Form(default=None),
    columnTypes: str | None = Form(default=None),
    mergeCellStrategy: str | None = Form(default=None),
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    gate_result = ensure_direct_excel_import_allowed_v2(
        actor_user_id=current_user.user_id,
        workspace_id=workspaceId,
    )
    if gate_result is not None:
        record_excel_import_audit_event_v2(
            action="import",
            actor_user_id=current_user.user_id,
            filename=file.filename or "import.xlsx",
            result=gate_result,
            workspace_id=workspaceId,
            request_options={"workspaceId": workspaceId, "directImportBlocked": True},
        )
        return _v2_response(gate_result, ok_message="ok")
    content = await file.read()
    result = import_excel_table_v2(
        content=content,
        filename=file.filename or "import.xlsx",
        actor_user_id=current_user.user_id,
        workspace_id=workspaceId,
        table_name=tableName,
        sheet_name=sheetName,
        header_row=headerRow,
        start_row=startRow,
        end_row=endRow,
        start_col=startCol,
        end_col=endCol,
        skip_rows=skipRows,
        column_types=columnTypes,
        merge_cell_strategy=mergeCellStrategy,
    )
    record_excel_import_audit_event_v2(
        action="import",
        actor_user_id=current_user.user_id,
        filename=file.filename or "import.xlsx",
        result=result,
        workspace_id=workspaceId,
        request_options={
            "workspaceId": workspaceId,
            "tableName": tableName,
            "sheetName": sheetName,
            "headerRow": headerRow,
            "startRow": startRow,
            "endRow": endRow,
            "startCol": startCol,
            "endCol": endCol,
            "skipRows": skipRows,
            "columnTypes": columnTypes,
            "mergeCellStrategy": mergeCellStrategy,
        },
    )
    return _v2_response(result, ok_message="ok")


@router.post(
    "/api/v2/table/import/excel/batch",
    summary="Import Excel workbook sheets as V2 Tables",
)
async def api_import_excel_workbook_v2(
    file: UploadFile = File(...),
    workspaceId: str | None = Form(default=None),
    tableName: str | None = Form(default=None),
    sheetNames: list[str] | None = Form(default=None),
    headerRow: int | None = Form(default=None),
    startRow: int | None = Form(default=None),
    endRow: int | None = Form(default=None),
    startCol: int | None = Form(default=None),
    endCol: int | None = Form(default=None),
    skipRows: int | None = Form(default=None),
    columnTypes: str | None = Form(default=None),
    mergeCellStrategy: str | None = Form(default=None),
    sheetOptions: str | None = Form(default=None),
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    gate_result = ensure_direct_excel_import_allowed_v2(
        actor_user_id=current_user.user_id,
        workspace_id=workspaceId,
    )
    if gate_result is not None:
        record_excel_import_audit_event_v2(
            action="batch_import",
            actor_user_id=current_user.user_id,
            filename=file.filename or "import.xlsx",
            result=gate_result,
            workspace_id=workspaceId,
            request_options={"workspaceId": workspaceId, "directImportBlocked": True},
        )
        return _v2_response(gate_result, ok_message="ok")
    content = await file.read()
    result = import_excel_workbook_v2(
        content=content,
        filename=file.filename or "import.xlsx",
        actor_user_id=current_user.user_id,
        workspace_id=workspaceId,
        table_name=tableName,
        sheet_names=sheetNames,
        header_row=headerRow,
        start_row=startRow,
        end_row=endRow,
        start_col=startCol,
        end_col=endCol,
        skip_rows=skipRows,
        column_types=columnTypes,
        merge_cell_strategy=mergeCellStrategy,
        sheet_options=sheetOptions,
    )
    record_excel_import_audit_event_v2(
        action="batch_import",
        actor_user_id=current_user.user_id,
        filename=file.filename or "import.xlsx",
        result=result,
        workspace_id=workspaceId,
        request_options={
            "workspaceId": workspaceId,
            "tableName": tableName,
            "sheetNames": sheetNames,
            "headerRow": headerRow,
            "startRow": startRow,
            "endRow": endRow,
            "startCol": startCol,
            "endCol": endCol,
            "skipRows": skipRows,
            "columnTypes": columnTypes,
            "mergeCellStrategy": mergeCellStrategy,
            "sheetOptions": sheetOptions,
        },
    )
    return _v2_response(result, ok_message="ok")


@router.post(
    "/api/v2/table/import/excel/preflight",
    summary="Create a governed Excel import plan",
)
async def api_preflight_excel_import_v2(
    file: UploadFile = File(...),
    workspaceId: str | None = Form(default=None),
    tableName: str | None = Form(default=None),
    sheetNames: list[str] | None = Form(default=None),
    headerRow: int | None = Form(default=None),
    startRow: int | None = Form(default=None),
    endRow: int | None = Form(default=None),
    startCol: int | None = Form(default=None),
    endCol: int | None = Form(default=None),
    skipRows: int | None = Form(default=None),
    columnTypes: str | None = Form(default=None),
    mergeCellStrategy: str | None = Form(default=None),
    sheetOptions: str | None = Form(default=None),
    sheetSelectionConfirmed: bool = Form(default=False),
    workbookMode: str | None = Form(default=None),
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    content = await file.read()
    result = preflight_excel_import_v2(
        content=content,
        filename=file.filename or "import.xlsx",
        actor_user_id=current_user.user_id,
        workspace_id=workspaceId,
        table_name=tableName,
        sheet_names=sheetNames,
        header_row=headerRow,
        start_row=startRow,
        end_row=endRow,
        start_col=startCol,
        end_col=endCol,
        skip_rows=skipRows,
        column_types=columnTypes,
        merge_cell_strategy=mergeCellStrategy,
        sheet_options=sheetOptions,
        sheet_selection_confirmed=sheetSelectionConfirmed,
        workbook_mode=workbookMode,
    )
    record_excel_import_audit_event_v2(
        action="preflight",
        actor_user_id=current_user.user_id,
        filename=file.filename or "import.xlsx",
        result=result,
        workspace_id=workspaceId,
        request_options={
            "workspaceId": workspaceId,
            "tableName": tableName,
            "sheetNames": sheetNames,
            "sheetSelectionConfirmed": sheetSelectionConfirmed,
        },
    )
    return _v2_response(result, ok_message="ok")


@router.get(
    "/api/v2/table/import/excel/plans/{import_id}",
    summary="Get a governed Excel import plan",
)
async def api_get_excel_import_plan_v2(
    import_id: str,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    return _v2_response(
        get_excel_import_plan_v2(import_id, actor_user_id=current_user.user_id),
        ok_message="ok",
    )


@router.post(
    "/api/v2/table/import/excel/plans/{import_id}/approve",
    summary="Approve a governed Excel import plan",
)
async def api_approve_excel_import_plan_v2(
    import_id: str,
    req: ExcelImportPlanApprovalRequest,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = approve_excel_import_plan_v2(
        import_id,
        actor_user_id=current_user.user_id,
        plan_version=req.planVersion,
    )
    record_excel_import_audit_event_v2(
        action="approve",
        actor_user_id=current_user.user_id,
        filename=import_id,
        result=result,
        workspace_id=(result.extra.get("importPlan") or {}).get("workspaceId"),
        request_options={"importId": import_id, "planVersion": req.planVersion},
    )
    return _v2_response(result, ok_message="ok")


@router.post(
    "/api/v2/table/import/excel/plans/{import_id}/publish",
    summary="Publish a governed Excel import plan",
)
async def api_publish_excel_import_plan_v2(
    import_id: str,
    req: ExcelImportPlanActionRequest,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    result = publish_excel_import_plan_v2(
        import_id,
        actor_user_id=current_user.user_id,
        plan_version=req.planVersion,
        warnings_acknowledged=req.warningsAcknowledged,
        sheet_selection_confirmed=req.sheetSelectionConfirmed,
    )
    record_excel_import_audit_event_v2(
        action="publish",
        actor_user_id=current_user.user_id,
        filename=import_id,
        result=result,
        workspace_id=(result.extra.get("importPlan") or {}).get("workspaceId"),
        request_options={
            "importId": import_id,
            "planVersion": req.planVersion,
            "warningsAcknowledged": req.warningsAcknowledged,
            "sheetSelectionConfirmed": req.sheetSelectionConfirmed,
        },
    )
    return _v2_response(result, ok_message="ok")


@router.post(
    "/api/v2/table/import/excel/preview",
    summary="Preview Excel Import as V2 Table",
)
async def api_preview_excel_import_v2(
    file: UploadFile = File(...),
    workspaceId: str | None = Form(default=None),
    tableName: str | None = Form(default=None),
    sheetName: str | None = Form(default=None),
    headerRow: int | None = Form(default=None),
    startRow: int | None = Form(default=None),
    endRow: int | None = Form(default=None),
    startCol: int | None = Form(default=None),
    endCol: int | None = Form(default=None),
    skipRows: int | None = Form(default=None),
    sampleLimit: int = Form(default=10),
    mergeCellStrategy: str | None = Form(default=None),
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    content = await file.read()
    result = preview_excel_table_import_v2(
        content=content,
        filename=file.filename or "import.xlsx",
        table_name=tableName,
        sheet_name=sheetName,
        header_row=headerRow,
        start_row=startRow,
        end_row=endRow,
        start_col=startCol,
        end_col=endCol,
        skip_rows=skipRows,
        sample_limit=sampleLimit,
        merge_cell_strategy=mergeCellStrategy,
    )
    record_excel_import_audit_event_v2(
        action="preview",
        actor_user_id=current_user.user_id,
        filename=file.filename or "import.xlsx",
        result=result,
        workspace_id=workspaceId,
        request_options={
            "workspaceId": workspaceId,
            "tableName": tableName,
            "sheetName": sheetName,
            "headerRow": headerRow,
            "startRow": startRow,
            "endRow": endRow,
            "startCol": startCol,
            "endCol": endCol,
            "skipRows": skipRows,
            "sampleLimit": sampleLimit,
            "mergeCellStrategy": mergeCellStrategy,
        },
    )
    return _v2_response(result, ok_message="ok")


@router.get(
    "/api/v2/table/import/excel/audit",
    summary="List recent Excel import audit events",
)
async def api_list_excel_import_audit_events_v2(
    workspaceId: str | None = None,
    action: str | None = None,
    limit: str | None = None,
    current_user: CurrentUser = Depends(get_current_v2_user),
):
    try:
        data = list_excel_import_audit_events_v2(
            actor_user_id=current_user.user_id,
            workspace_id=workspaceId,
            action=action,
            limit=limit,
        )
    except ExcelImportAuditQueryError as exc:
        message = exc.message
        return JSONResponse(
            status_code=400,
            content={
                "code": 1,
                "message": message,
                "data": {
                    "ok": False,
                    "type": "error",
                    "error": {"reason": exc.reason, "message": message},
                },
            },
        )
    return {"code": 0, "message": "ok", "data": data}
