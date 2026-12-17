from __future__ import annotations

import logging
import sqlite3
import uuid
from datetime import datetime
from typing import Any

from app.capabilities.result_serialization import serialize_table_command_result
from app.capabilities.results import TableCommandResultV2
from app.services.excel_import_audit_store_v2 import (
    ExcelImportAuditStoreError,
    clear_excel_import_audit_events,
    load_excel_import_audit_events,
    persist_excel_import_audit_event,
)


logger = logging.getLogger(__name__)

MAX_EXCEL_IMPORT_AUDIT_EVENTS = 200
EXCEL_IMPORT_AUDIT_ACTIONS = {
    "preview",
    "preflight",
    "approve",
    "publish",
    "import",
    "batch_import",
}
_audit_events: list[dict[str, Any]] = []
_audit_sequence = 0


class ExcelImportAuditQueryError(ValueError):
    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason
        self.message = message


def _now_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def _compact_imported_tables(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    compacted: list[dict[str, Any]] = []
    for item in value[:50]:
        if not isinstance(item, dict):
            continue
        compacted.append(
            {
                key: item.get(key)
                for key in ("tableId", "workspaceId", "tableName", "sheetName", "rows", "columns")
                if item.get(key) is not None
            }
        )
    return compacted


def _response_payload(result: TableCommandResultV2) -> dict[str, Any]:
    payload = serialize_table_command_result(result)
    if isinstance(payload.get("importPreview"), dict):
        preview = payload["importPreview"]
        payload.setdefault("diagnostics", preview.get("diagnostics"))
        payload.setdefault("warningSummary", preview.get("warningSummary"))
    return payload


def record_excel_import_audit_event_v2(
    *,
    action: str,
    actor_user_id: str,
    filename: str,
    result: TableCommandResultV2,
    workspace_id: str | None = None,
    request_options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    global _audit_sequence
    if action not in EXCEL_IMPORT_AUDIT_ACTIONS:
        raise ValueError(
            f"invalid Excel import audit action: {action}. "
            f"Expected one of {', '.join(sorted(EXCEL_IMPORT_AUDIT_ACTIONS))}."
        )

    payload = _response_payload(result)
    diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    error = payload.get("error") if isinstance(payload.get("error"), dict) else {}
    warning_summary = payload.get("warningSummary")
    if not isinstance(warning_summary, dict):
        warning_summary = diagnostics.get("warningSummary") if isinstance(diagnostics, dict) else {}
    if not isinstance(warning_summary, dict):
        warning_summary = {"count": 0, "types": {}}
    elif "count" not in warning_summary:
        severity_counts = {
            key: int(value or 0)
            for key, value in warning_summary.items()
            if key in {"blocking", "confirmation_required", "info"}
        }
        warning_summary = {
            **warning_summary,
            "count": sum(severity_counts.values()),
            "types": severity_counts,
        }

    table_ids = payload.get("tableIds")
    if not isinstance(table_ids, list):
        table_id = payload.get("tableId")
        table_ids = [table_id] if table_id else []

    resolved_workspace_id = payload.get("workspaceId") or workspace_id
    imported_tables = _compact_imported_tables(payload.get("importedTables"))
    if not imported_tables and payload.get("tableId"):
        imported_tables = [{
            "tableId": payload.get("tableId"),
            "workspaceId": resolved_workspace_id,
            "rows": diagnostics.get("rows"),
            "columns": diagnostics.get("columns"),
            "sheetName": diagnostics.get("sheetName"),
        }]

    _audit_sequence += 1
    event = {
        "id": f"excel_import_audit_{_audit_sequence:06d}_{uuid.uuid4().hex[:8]}",
        "createdAt": _now_iso(),
        "action": action,
        "actorUserId": actor_user_id,
        "workspaceId": resolved_workspace_id,
        "filename": filename,
        "ok": bool(result.ok),
        "message": payload.get("content") or result.content,
        "reason": error.get("reason") if error else None,
        "tableIds": table_ids[:50],
        "importedTables": imported_tables,
        "diagnostics": diagnostics,
        "warningSummary": warning_summary,
        "request": {key: value for key, value in (request_options or {}).items() if value not in (None, "", [])},
    }
    _audit_events.append(event)
    if len(_audit_events) > MAX_EXCEL_IMPORT_AUDIT_EVENTS:
        del _audit_events[: len(_audit_events) - MAX_EXCEL_IMPORT_AUDIT_EVENTS]
    try:
        persist_excel_import_audit_event(event)
    except (sqlite3.Error, ExcelImportAuditStoreError):
        logger.exception("failed to persist Excel import audit event")
    return dict(event)


def list_excel_import_audit_events_v2(
    *,
    actor_user_id: str,
    workspace_id: str | None = None,
    action: str | None = None,
    limit: Any = 50,
) -> dict[str, Any]:
    if limit is None:
        resolved_limit = 50
    else:
        try:
            resolved_limit = max(1, min(int(limit), 200))
        except (TypeError, ValueError) as exc:
            raise ExcelImportAuditQueryError(
                "invalid_audit_limit",
                f"invalid Excel import audit limit: {limit}. Expected an integer between 1 and 200.",
            ) from exc
    if action and action not in EXCEL_IMPORT_AUDIT_ACTIONS:
        raise ExcelImportAuditQueryError(
            "invalid_audit_action",
            f"invalid Excel import audit action: {action}. Expected one of {', '.join(sorted(EXCEL_IMPORT_AUDIT_ACTIONS))}.",
        )
    try:
        events = load_excel_import_audit_events(
            actor_user_id=actor_user_id,
            workspace_id=workspace_id,
            action=action,
            limit=resolved_limit,
        )
    except (sqlite3.Error, ExcelImportAuditStoreError):
        logger.exception("failed to load Excel import audit events; using memory fallback")
        events = [
            dict(event)
            for event in reversed(_audit_events)
            if event.get("actorUserId") == actor_user_id
            and (not workspace_id or event.get("workspaceId") == workspace_id)
            and (not action or event.get("action") == action)
        ][:resolved_limit]

    ok_count = sum(1 for event in events if event.get("ok"))
    action_counts: dict[str, int] = {}
    warning_type_counts: dict[str, int] = {}
    warning_type_event_counts: dict[str, int] = {}
    failure_reason_counts: dict[str, int] = {}
    workspace_counts: dict[str, int] = {}
    warning_event_count = 0
    latest_created_at: str | None = None
    oldest_created_at: str | None = None
    for event in events:
        event_action = str(event.get("action") or "unknown")
        action_counts[event_action] = action_counts.get(event_action, 0) + 1
        if event.get("workspaceId"):
            key = str(event["workspaceId"])
            workspace_counts[key] = workspace_counts.get(key, 0) + 1
        if not event.get("ok"):
            reason = str(event.get("reason") or "unknown")
            failure_reason_counts[reason] = failure_reason_counts.get(reason, 0) + 1
        warning_summary = event.get("warningSummary") if isinstance(event.get("warningSummary"), dict) else {}
        warning_count = int(warning_summary.get("count") or 0)
        if warning_count > 0:
            warning_event_count += 1
        warning_types = warning_summary.get("types")
        if isinstance(warning_types, dict):
            for warning_type, count in warning_types.items():
                key = str(warning_type)
                count_for_type = int(count or 0)
                warning_type_counts[key] = warning_type_counts.get(key, 0) + count_for_type
                if count_for_type > 0:
                    warning_type_event_counts[key] = warning_type_event_counts.get(key, 0) + 1
        created_at = event.get("createdAt")
        if isinstance(created_at, str) and (latest_created_at is None or created_at > latest_created_at):
            latest_created_at = created_at
        if isinstance(created_at, str) and (oldest_created_at is None or created_at < oldest_created_at):
            oldest_created_at = created_at

    return {
        "type": "excel_import_audit_events",
        "count": len(events),
        "summary": {
            "okCount": ok_count,
            "failedCount": len(events) - ok_count,
            "actionCounts": dict(sorted(action_counts.items())),
            "warningEventCount": warning_event_count,
            "warningFreeEventCount": len(events) - warning_event_count,
            "warningTypeCounts": dict(sorted(warning_type_counts.items())),
            "warningTypeEventCounts": dict(sorted(warning_type_event_counts.items())),
            "failureReasonCounts": dict(sorted(failure_reason_counts.items())),
            "workspaceCounts": dict(sorted(workspace_counts.items())),
            "oldestCreatedAt": oldest_created_at,
            "latestCreatedAt": latest_created_at,
            "filters": {"workspaceId": workspace_id, "action": action, "limit": resolved_limit},
        },
        "events": events,
    }


def reset_excel_import_audit_log_v2() -> None:
    global _audit_sequence
    _audit_events.clear()
    _audit_sequence = 0
    try:
        clear_excel_import_audit_events()
    except (sqlite3.Error, ExcelImportAuditStoreError):
        logger.exception("failed to clear Excel import audit events")
