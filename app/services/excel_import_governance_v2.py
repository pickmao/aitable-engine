from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.capabilities.result_serialization import serialize_table_command_result
from app.capabilities.results import TableCommandResultV2
from app.services.collaboration_service_v2 import (
    CollaborationError,
    require_workspace_role_v2,
    resolve_workspace_role_v2,
)
from app.services.collaboration_store_v2 import get_collaboration_store_v2
from app.services.excel_import_contracts_v2 import ExcelImportError
from app.services.excel_import_plan_store_v2 import (
    ExcelImportPlanStoreError,
    claim_excel_import_plan_for_publish,
    create_excel_import_plan_record,
    load_excel_import_plan_record,
    save_excel_import_plan_record,
)
from app.services.excel_import_service_v2 import (
    _visible_sheet_names,
    build_table_from_excel_bytes,
    import_excel_table_v2,
    import_excel_workbook_v2,
)
from app.services.excel_import_validation_v2 import (
    normalize_sheet_names,
    parse_column_type_overrides,
    parse_merge_cell_strategy,
    parse_sheet_import_options,
    sheet_int_option,
    validate_excel_import_file,
)
from app.services.table_store_provider_v2 import get_table_store_v2
from app.services.workspace_service_v2 import ensure_workspace_context_v2


BLOCKING_SEVERITY = "blocking"
CONFIRMATION_SEVERITY = "confirmation_required"
INFO_SEVERITY = "info"

CONFIRMATION_WARNING_TYPES = {
    "column_type_conversion_failed",
    "dynamic_array_formulas_ignored",
    "excel_auto_filter_conditions_ignored",
    "external_workbook_formulas_ignored",
    "formulas_static_values",
    "merged_cells",
}
HIGH_RISK_WARNING_TYPES = {
    "dynamic_array_formulas_ignored",
    "external_workbook_formulas_ignored",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _error_result(
    reason: str,
    message: str,
    *,
    status_code: int = 400,
    detail: dict[str, Any] | None = None,
) -> TableCommandResultV2:
    error = {
        "type": "excel_import_governance_error",
        "reason": reason,
        "message": message,
        "statusCode": status_code,
    }
    if detail:
        error["detail"] = detail
    return TableCommandResultV2(ok=False, type="error", content=message, error=error)


def _exception_result(exc: Exception) -> TableCommandResultV2:
    if isinstance(exc, ExcelImportError):
        return _error_result(exc.reason, exc.message, detail=exc.detail)
    if isinstance(exc, ExcelImportPlanStoreError):
        status = 404 if exc.reason == "import_plan_not_found" else 409
        return _error_result(exc.reason, exc.message, status_code=status)
    if isinstance(exc, CollaborationError):
        return _error_result(
            exc.error_type,
            str(exc),
            status_code=exc.status_code,
        )
    return _error_result("invalid_excel_import_plan", str(exc) or "Excel import plan is invalid.")


def _workspace_access(actor_user_id: str, workspace_id: str | None) -> dict[str, Any]:
    context = ensure_workspace_context_v2(
        actor_user_id=actor_user_id,
        workspace_id=workspace_id,
    )
    resolved_workspace_id = str(context.get("workspaceId") or "")
    role = require_workspace_role_v2(resolved_workspace_id, actor_user_id, {"owner", "editor"})
    member_count = get_collaboration_store_v2().count_active_members(resolved_workspace_id)
    return {
        "workspaceId": resolved_workspace_id,
        "role": role,
        "memberCount": member_count,
        "sharedWorkspace": member_count > 1,
    }


def ensure_direct_excel_import_allowed_v2(
    *, actor_user_id: str, workspace_id: str | None
) -> TableCommandResultV2 | None:
    """Keep legacy direct imports for personal workspaces only."""

    try:
        access = _workspace_access(actor_user_id, workspace_id)
    except Exception as exc:  # noqa: BLE001
        return _exception_result(exc)
    if access["sharedWorkspace"]:
        return _error_result(
            "import_plan_required",
            "共享工作区必须先完成导入预检、风险确认和必要的审批。",
            status_code=409,
            detail={"workspaceId": access["workspaceId"]},
        )
    return None


def _workspace_tables(workspace_id: str) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []
    for state in get_table_store_v2().list_table_states(limit=500):
        source = state.get("source") if isinstance(state.get("source"), dict) else {}
        if str(source.get("workspaceId") or "") != workspace_id:
            continue
        table = state.get("table") if isinstance(state.get("table"), dict) else {}
        meta = table.get("meta") if isinstance(table.get("meta"), dict) else {}
        tables.append(
            {
                "tableId": str(state.get("tableId") or ""),
                "name": str(meta.get("name") or ""),
                "updatedAt": str(state.get("updatedAt") or ""),
            }
        )
    return sorted(tables, key=lambda item: (item["tableId"], item["updatedAt"]))


def _workspace_context_version(workspace_id: str) -> str:
    canonical = json.dumps(_workspace_tables(workspace_id), ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _warning_severity(warning_type: str) -> str:
    return CONFIRMATION_SEVERITY if warning_type in CONFIRMATION_WARNING_TYPES else INFO_SEVERITY


def _annotate_warning(warning: dict[str, Any], sheet_name: str) -> dict[str, Any]:
    warning_type = str(warning.get("type") or "excel_import_notice")
    return {
        **warning,
        "type": warning_type,
        "sheetName": sheet_name,
        "severity": _warning_severity(warning_type),
    }


def _synthetic_warning(
    warning_type: str,
    message: str,
    severity: str,
    **detail: Any,
) -> dict[str, Any]:
    warning = {"type": warning_type, "message": message, "severity": severity}
    if detail:
        warning["detail"] = detail
    return warning


def _warning_summary(warnings: list[dict[str, Any]]) -> dict[str, int]:
    summary = {BLOCKING_SEVERITY: 0, CONFIRMATION_SEVERITY: 0, INFO_SEVERITY: 0}
    for warning in warnings:
        severity = str(warning.get("severity") or INFO_SEVERITY)
        summary[severity] = summary.get(severity, 0) + 1
    return summary


def _column_summary(table: dict[str, Any]) -> list[dict[str, Any]]:
    columns = table.get("columns") if isinstance(table.get("columns"), list) else []
    return [
        {
            "id": column.get("id"),
            "name": column.get("name"),
            "type": column.get("type"),
        }
        for column in columns
        if isinstance(column, dict)
    ]


def _table_name_for_sheet(
    *,
    filename: str,
    base_table_name: str | None,
    sheet_name: str,
    selected_count: int,
    sheet_options: dict[str, Any],
) -> str:
    configured = str(sheet_options.get("tableName") or "").strip()
    if configured:
        return configured
    base = str(base_table_name or "").strip() or Path(filename).stem or sheet_name
    return f"{base} - {sheet_name}" if selected_count > 1 else base


def _parse_sheet(
    *,
    content: bytes,
    filename: str,
    sheet_name: str,
    table_name: str,
    options: dict[str, Any],
    defaults: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    raw_column_types = options.get("columnTypes", defaults.get("columnTypes"))
    column_type_overrides = None
    if raw_column_types not in (None, ""):
        column_type_overrides = parse_column_type_overrides(
            raw_column_types if isinstance(raw_column_types, str) else json.dumps(raw_column_types)
        )
    merge_strategy = parse_merge_cell_strategy(
        str(options.get("mergeCellStrategy") or defaults.get("mergeCellStrategy") or "") or None
    )
    resolved = {
        "tableName": table_name,
        "headerRow": sheet_int_option(options, "headerRow", defaults.get("headerRow")),
        "startRow": sheet_int_option(options, "startRow", defaults.get("startRow")),
        "endRow": sheet_int_option(options, "endRow", defaults.get("endRow")),
        "startCol": sheet_int_option(options, "startCol", defaults.get("startCol")),
        "endCol": sheet_int_option(options, "endCol", defaults.get("endCol")),
        "skipRows": sheet_int_option(options, "skipRows", defaults.get("skipRows")),
        "columnTypes": column_type_overrides,
        "mergeCellStrategy": merge_strategy,
    }
    table, import_info = build_table_from_excel_bytes(
        content,
        filename=filename,
        table_name=table_name,
        sheet_name=sheet_name,
        header_row=resolved["headerRow"],
        start_row=resolved["startRow"],
        end_row=resolved["endRow"],
        start_col=resolved["startCol"],
        end_col=resolved["endCol"],
        skip_rows=resolved["skipRows"],
        column_type_overrides=column_type_overrides,
        merge_cell_strategy=merge_strategy,
    )
    return table, import_info, resolved


def _public_plan(plan: dict[str, Any], actor_user_id: str) -> dict[str, Any]:
    workspace_id = str(plan.get("workspaceId") or "")
    actor_role = resolve_workspace_role_v2(workspace_id, actor_user_id)
    status = str(plan.get("status") or "")
    blockers = int((plan.get("warningSummary") or {}).get(BLOCKING_SEVERITY) or 0)
    approved = bool(plan.get("approvedBy")) or not plan.get("requiresOwnerApproval")
    result = {key: value for key, value in plan.items() if key not in {"options"}}
    result["actorRole"] = actor_role
    result["canCurrentActorApprove"] = actor_role == "owner" and status == "pending_approval"
    result["canCurrentActorPublish"] = (
        actor_role in {"owner", "editor"}
        and status in {"ready_for_review", "approved", "published"}
        and blockers == 0
        and approved
    )
    return result


def preflight_excel_import_v2(
    *,
    content: bytes,
    filename: str,
    actor_user_id: str,
    workspace_id: str | None = None,
    table_name: str | None = None,
    sheet_names: list[str] | None = None,
    header_row: int | None = None,
    start_row: int | None = None,
    end_row: int | None = None,
    start_col: int | None = None,
    end_col: int | None = None,
    skip_rows: int | None = None,
    column_types: str | None = None,
    merge_cell_strategy: str | None = None,
    sheet_options: str | None = None,
    sheet_selection_confirmed: bool = False,
    workbook_mode: str | None = None,
) -> TableCommandResultV2:
    try:
        access = _workspace_access(actor_user_id, workspace_id)
        if workbook_mode:
            from app.services.workbooks import enabled
            if workbook_mode != "template" or not enabled(access["workspaceId"]):
                return _error_result("unsupported_workbook_mode", "工作簿模板功能未启用或模式无效。")
        validate_excel_import_file(content, filename)
        visible_sheet_names = _visible_sheet_names(content)
        if not visible_sheet_names:
            raise ExcelImportError("empty_workbook", "Excel 文件没有可见工作表。")
        selected_sheet_names = normalize_sheet_names(sheet_names)
        if not selected_sheet_names or not sheet_selection_confirmed:
            return _error_result(
                "sheet_selection_required",
                "请明确选择要导入的工作表并确认选择。",
                status_code=409,
                detail={"sheets": visible_sheet_names},
            )
        missing = [name for name in selected_sheet_names if name not in visible_sheet_names]
        if missing:
            raise ExcelImportError(
                "sheet_not_found",
                "部分工作表不存在或不可见。",
                detail={"missingSheets": missing, "sheets": visible_sheet_names},
            )
        parsed_options = parse_sheet_import_options(sheet_options)
        defaults = {
            "headerRow": header_row,
            "startRow": start_row,
            "endRow": end_row,
            "startCol": start_col,
            "endCol": end_col,
            "skipRows": skip_rows,
            "columnTypes": column_types,
            "mergeCellStrategy": merge_cell_strategy,
        }

        sheet_plans: list[dict[str, Any]] = []
        resolved_options: dict[str, dict[str, Any]] = {}
        warnings: list[dict[str, Any]] = []
        table_names: list[str] = []
        total_rows = 0
        for sheet_name in selected_sheet_names:
            current_options = parsed_options.get(sheet_name, {})
            resolved_table_name = _table_name_for_sheet(
                filename=filename,
                base_table_name=table_name,
                sheet_name=sheet_name,
                selected_count=len(selected_sheet_names),
                sheet_options=current_options,
            )
            table_names.append(resolved_table_name)
            try:
                table, import_info, resolved = _parse_sheet(
                    content=content,
                    filename=filename,
                    sheet_name=sheet_name,
                    table_name=resolved_table_name,
                    options=current_options,
                    defaults=defaults,
                )
            except ExcelImportError as exc:
                warnings.append(
                    {
                        "type": exc.reason,
                        "message": exc.message,
                        "detail": exc.detail,
                        "sheetName": sheet_name,
                        "severity": BLOCKING_SEVERITY,
                    }
                )
                continue
            resolved_options[sheet_name] = resolved
            current_warnings = [
                _annotate_warning(item, sheet_name)
                for item in import_info.get("warnings", [])
                if isinstance(item, dict)
            ]
            warnings.extend(current_warnings)
            rows = int(import_info.get("rows") or 0)
            total_rows += rows
            sheet_plans.append(
                {
                    "sheetName": sheet_name,
                    "tableName": resolved_table_name,
                    "headerRow": import_info.get("headerRow"),
                    "dataRange": import_info.get("dataRange"),
                    "skipRows": import_info.get("skipRows"),
                    "rows": rows,
                    "columns": int(import_info.get("columns") or 0),
                    "columnDefs": _column_summary(table),
                    "titleCandidates": import_info.get("titleCandidates", []),
                    "suggestedTableName": import_info.get("suggestedTableName"),
                    "titleConfidence": import_info.get("titleConfidence", "none"),
                    "warnings": current_warnings,
                }
            )

        if len(selected_sheet_names) > 1:
            warnings.append(
                _synthetic_warning(
                    "multiple_sheets_selected",
                    f"将把 {len(selected_sheet_names)} 个工作表发布为独立数据表。",
                    CONFIRMATION_SEVERITY,
                    selectedSheets=selected_sheet_names,
                )
            )
        excluded_sheets = [name for name in visible_sheet_names if name not in selected_sheet_names]
        if excluded_sheets:
            warnings.append(
                _synthetic_warning(
                    "sheets_excluded",
                    "未选中的工作表不会导入。",
                    INFO_SEVERITY,
                    excludedSheets=excluded_sheets,
                )
            )

        normalized_names = [name.strip().casefold() for name in table_names if name.strip()]
        duplicate_names = sorted({name for name in normalized_names if normalized_names.count(name) > 1})
        if duplicate_names:
            warnings.append(
                _synthetic_warning(
                    "duplicate_table_names",
                    "多个工作表会生成同名数据表，请先修改表名。",
                    BLOCKING_SEVERITY,
                    tableNames=duplicate_names,
                )
            )
        existing_names = {
            item["name"].strip().casefold(): item["name"]
            for item in _workspace_tables(access["workspaceId"])
            if item["name"].strip()
        }
        conflicts = sorted({existing_names[name] for name in normalized_names if name in existing_names})
        if conflicts:
            warnings.append(
                _synthetic_warning(
                    "table_name_conflict",
                    "工作区中已存在同名数据表，请先修改表名。",
                    BLOCKING_SEVERITY,
                    tableNames=conflicts,
                )
            )

        summary = _warning_summary(warnings)
        has_high_risk_warning = any(
            str(warning.get("type") or "") in HIGH_RISK_WARNING_TYPES for warning in warnings
        )
        if has_high_risk_warning or len(selected_sheet_names) > 10 or total_rows > 10000:
            risk_level = "high"
        elif len(selected_sheet_names) > 1 or summary[CONFIRMATION_SEVERITY] > 0:
            risk_level = "medium"
        else:
            risk_level = "low"
        requires_owner_approval = bool(
            access["sharedWorkspace"] and access["role"] == "editor" and risk_level != "low"
        )
        if summary[BLOCKING_SEVERITY] > 0:
            status = "needs_decision"
        elif requires_owner_approval:
            status = "pending_approval"
        else:
            status = "ready_for_review"

        created_at = _now()
        try:
            ttl_hours = max(1, min(int(os.getenv("EXCEL_IMPORT_PLAN_TTL_HOURS") or "24"), 168))
        except ValueError:
            ttl_hours = 24
        import_id = "eip_" + uuid.uuid4().hex
        sha256 = hashlib.sha256(content).hexdigest()
        plan = {
            "importId": import_id,
            "planVersion": 1,
            "status": status,
            "workspaceId": access["workspaceId"],
            "createdBy": actor_user_id,
            "createdByRole": access["role"],
            "createdAt": _iso(created_at),
            "updatedAt": _iso(created_at),
            "expiresAt": _iso(created_at + timedelta(hours=ttl_hours)),
            "source": {
                "filename": filename,
                "sizeBytes": len(content),
                "sha256": sha256,
                "visibleSheets": visible_sheet_names,
            },
            "selectedSheets": selected_sheet_names,
            "sheetSelectionConfirmed": True,
            "excludedSheets": excluded_sheets,
            "sheets": sheet_plans,
            "warnings": warnings,
            "warningSummary": summary,
            "requiresAcknowledgement": summary[CONFIRMATION_SEVERITY] > 0,
            "riskLevel": risk_level,
            "requiresOwnerApproval": requires_owner_approval,
            "approvedBy": None,
            "approvedAt": None,
            "sharedWorkspace": access["sharedWorkspace"],
            "workspaceMemberCount": access["memberCount"],
            "workspaceContextVersion": _workspace_context_version(access["workspaceId"]),
            "idempotencyKey": hashlib.sha256(f"{import_id}:{sha256}".encode("utf-8")).hexdigest(),
            **({"workbookMode": workbook_mode} if workbook_mode else {}),
            "options": {
                "tableName": table_name,
                "sheetNames": selected_sheet_names,
                "sheetOptions": resolved_options,
            },
        }
        create_excel_import_plan_record(plan, content)
        public_plan = _public_plan(plan, actor_user_id)
        return TableCommandResultV2(
            ok=True,
            type="excel_import_plan",
            content="Excel 导入方案已生成，请核对后发布。",
            extra={
                "importPlan": public_plan,
                "warnings": public_plan.get("warnings", []),
                "warningSummary": public_plan.get("warningSummary", {}),
            },
            workspace_id=access["workspaceId"],
        )
    except Exception as exc:  # noqa: BLE001
        return _exception_result(exc)


def _load_authorized_plan(
    import_id: str,
    *,
    actor_user_id: str,
    include_content: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    record = load_excel_import_plan_record(import_id, include_content=include_content)
    if record is None:
        raise ExcelImportPlanStoreError("import_plan_not_found", "Import plan does not exist.")
    plan = record["plan"]
    workspace_id = str(plan.get("workspaceId") or "")
    role = require_workspace_role_v2(workspace_id, actor_user_id, {"owner", "editor"})
    if actor_user_id != plan.get("createdBy") and role != "owner":
        raise CollaborationError(
            "Only the plan creator or workspace owner can access this import plan.",
            error_type="permission_denied",
            status_code=403,
        )
    if _now() > datetime.fromisoformat(str(plan["expiresAt"]).replace("Z", "+00:00")):
        if plan.get("status") not in {"published", "expired"}:
            plan = {**plan, "status": "expired", "updatedAt": _iso(_now())}
            save_excel_import_plan_record(plan, clear_content=True)
        raise ExcelImportPlanStoreError("import_plan_expired", "Import plan has expired.")
    return record, {"role": role, "workspaceId": workspace_id}


def get_excel_import_plan_v2(
    import_id: str, *, actor_user_id: str
) -> TableCommandResultV2:
    try:
        record, access = _load_authorized_plan(import_id, actor_user_id=actor_user_id)
        return TableCommandResultV2(
            ok=True,
            type="excel_import_plan",
            content="Excel import plan loaded.",
            extra={"importPlan": _public_plan(record["plan"], actor_user_id)},
            workspace_id=access["workspaceId"],
        )
    except Exception as exc:  # noqa: BLE001
        return _exception_result(exc)


def approve_excel_import_plan_v2(
    import_id: str,
    *,
    actor_user_id: str,
    plan_version: int,
) -> TableCommandResultV2:
    try:
        record, _ = _load_authorized_plan(import_id, actor_user_id=actor_user_id)
        plan = record["plan"]
        workspace_id = str(plan.get("workspaceId") or "")
        require_workspace_role_v2(workspace_id, actor_user_id, {"owner"})
        if int(plan.get("planVersion") or 0) != int(plan_version):
            raise ExcelImportPlanStoreError("stale_import_plan", "Import plan version is stale.")
        if plan.get("status") != "pending_approval":
            raise ExcelImportPlanStoreError(
                "import_plan_not_approvable", "Import plan is not waiting for approval."
            )
        now = _iso(_now())
        plan = {
            **plan,
            "planVersion": int(plan_version) + 1,
            "status": "approved",
            "approvedBy": actor_user_id,
            "approvedAt": now,
            "updatedAt": now,
        }
        save_excel_import_plan_record(plan)
        return TableCommandResultV2(
            ok=True,
            type="excel_import_plan",
            content="Excel import plan approved.",
            extra={"importPlan": _public_plan(plan, actor_user_id)},
            workspace_id=workspace_id,
        )
    except Exception as exc:  # noqa: BLE001
        return _exception_result(exc)


def _result_from_payload(payload: dict[str, Any]) -> TableCommandResultV2:
    stable_keys = {
        "ok",
        "type",
        "content",
        "tableId",
        "table",
        "tables",
        "history",
        "preview",
        "previewRef",
        "appliedTx",
        "currentVersion",
        "workspaceId",
        "conversationId",
        "error",
        "count",
        "historyCount",
    }
    return TableCommandResultV2(
        ok=bool(payload.get("ok")),
        type=str(payload.get("type") or "table"),
        content=str(payload.get("content") or ""),
        table_id=payload.get("tableId"),
        table=payload.get("table"),
        tables=payload.get("tables"),
        history=payload.get("history"),
        preview=payload.get("preview"),
        preview_ref=payload.get("previewRef"),
        applied_tx=payload.get("appliedTx"),
        current_version=payload.get("currentVersion"),
        workspace_id=payload.get("workspaceId"),
        conversation_id=payload.get("conversationId"),
        error=payload.get("error"),
        extra={key: value for key, value in payload.items() if key not in stable_keys},
    )


def publish_excel_import_plan_v2(
    import_id: str,
    *,
    actor_user_id: str,
    plan_version: int,
    warnings_acknowledged: bool,
    sheet_selection_confirmed: bool,
) -> TableCommandResultV2:
    try:
        record, access = _load_authorized_plan(
            import_id,
            actor_user_id=actor_user_id,
            include_content=True,
        )
        plan = record["plan"]
        if int(plan.get("planVersion") or 0) != int(plan_version):
            raise ExcelImportPlanStoreError("stale_import_plan", "Import plan version is stale.")
        if plan.get("status") == "published":
            stored_result = record.get("publishResult")
            if isinstance(stored_result, dict):
                return _result_from_payload(stored_result)
            raise ExcelImportPlanStoreError(
                "missing_publish_result", "Published import plan has no stored result."
            )
        if not sheet_selection_confirmed or not plan.get("sheetSelectionConfirmed"):
            return _error_result(
                "sheet_selection_required",
                "发布前必须再次确认工作表选择。",
                status_code=409,
            )
        if int((plan.get("warningSummary") or {}).get(BLOCKING_SEVERITY) or 0) > 0:
            return _error_result(
                "blocking_import_warnings",
                "导入方案仍有阻断问题，请修正后重新预检。",
                status_code=409,
                detail={"warnings": plan.get("warnings", [])},
            )
        if plan.get("requiresAcknowledgement") and not warnings_acknowledged:
            return _error_result(
                "import_warnings_not_acknowledged",
                "请确认风险警告后再发布。",
                status_code=409,
            )
        if plan.get("requiresOwnerApproval") and not plan.get("approvedBy"):
            return _error_result(
                "owner_approval_required",
                "该导入方案需要工作区所有者审批。",
                status_code=409,
            )
        current_context_version = _workspace_context_version(access["workspaceId"])
        if current_context_version != plan.get("workspaceContextVersion"):
            now = _iso(_now())
            plan = {**plan, "status": "needs_decision", "updatedAt": now}
            save_excel_import_plan_record(plan)
            return _error_result(
                "workspace_changed_since_preflight",
                "预检后工作区数据表已发生变化，请重新预检。",
                status_code=409,
            )

        claimed = claim_excel_import_plan_for_publish(
            import_id,
            plan_version=plan_version,
            publishing_at=_iso(_now()),
        )
        if claimed.get("alreadyPublished"):
            stored_result = claimed.get("publishResult")
            if isinstance(stored_result, dict):
                return _result_from_payload(stored_result)
            raise ExcelImportPlanStoreError(
                "missing_publish_result", "Published import plan has no stored result."
            )

        content = claimed.get("content") or b""
        options = plan.get("options") if isinstance(plan.get("options"), dict) else {}
        selected_sheets = options.get("sheetNames") if isinstance(options.get("sheetNames"), list) else []
        stored_sheet_options = (
            options.get("sheetOptions") if isinstance(options.get("sheetOptions"), dict) else {}
        )
        sheet_options_json = json.dumps(stored_sheet_options, ensure_ascii=False)
        if plan.get("workbookMode") == "template":
            from app.services.workbooks import publish_template
            try:
                result = publish_template(plan, content, actor_user_id, access["workspaceId"])
            except Exception as exc:
                result = _exception_result(exc)
        elif len(selected_sheets) == 1:
            sheet_name = selected_sheets[0]
            sheet_option = stored_sheet_options.get(sheet_name, {})
            column_types_value = sheet_option.get("columnTypes")
            result = import_excel_table_v2(
                content=content,
                filename=str((plan.get("source") or {}).get("filename") or "import.xlsx"),
                actor_user_id=actor_user_id,
                workspace_id=access["workspaceId"],
                table_name=sheet_option.get("tableName"),
                sheet_name=sheet_name,
                header_row=sheet_option.get("headerRow"),
                start_row=sheet_option.get("startRow"),
                end_row=sheet_option.get("endRow"),
                start_col=sheet_option.get("startCol"),
                end_col=sheet_option.get("endCol"),
                skip_rows=sheet_option.get("skipRows"),
                column_types=json.dumps(column_types_value) if column_types_value else None,
                merge_cell_strategy=sheet_option.get("mergeCellStrategy"),
            )
        else:
            result = import_excel_workbook_v2(
                content=content,
                filename=str((plan.get("source") or {}).get("filename") or "import.xlsx"),
                actor_user_id=actor_user_id,
                workspace_id=access["workspaceId"],
                table_name=options.get("tableName"),
                sheet_names=selected_sheets,
                sheet_options=sheet_options_json,
            )

        now = _iso(_now())
        if result.ok:
            published_plan = {
                **plan,
                "status": "published",
                "updatedAt": now,
                "publishedAt": now,
                "publishedBy": actor_user_id,
                "warningsAcknowledgedBy": actor_user_id if warnings_acknowledged else None,
            }
            result.extra = {
                **result.extra,
                "importPlan": _public_plan(published_plan, actor_user_id),
                "idempotencyKey": plan.get("idempotencyKey"),
            }
            payload = serialize_table_command_result(result)
            save_excel_import_plan_record(
                published_plan,
                publish_result=payload,
                clear_content=True,
            )
            return result

        failed_plan = {**plan, "status": "failed", "updatedAt": now, "failedAt": now}
        payload = serialize_table_command_result(result)
        save_excel_import_plan_record(failed_plan, publish_result=payload)
        return result
    except Exception as exc:  # noqa: BLE001
        return _exception_result(exc)
