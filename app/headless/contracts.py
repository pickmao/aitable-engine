"""Protocol-neutral result envelope for headless tools."""

from __future__ import annotations

import json
from typing import Any

from fastapi.encoders import jsonable_encoder

from app.capabilities.context import CapabilityContext
from app.capabilities.result_serialization import serialize_table_command_result
from app.capabilities.results import TableCommandResultV2


RETRYABLE_ERROR_TYPES = frozenset(
    {
        "conflict",
        "rate_limited",
        "stale_context",
        "stale_cursor",
        "store_unavailable",
        "timeout",
    }
)


def _interaction_for(
    tool_name: str,
    *,
    data: Any | None = None,
    error_type: str | None = None,
) -> dict[str, str] | None:
    if tool_name == "open_table_view":
        return {
            "requirement": "native_view",
            "recommendedSurface": "native_app",
            "reasonCode": "table_view_handoff",
            "fallback": "structured_link",
        }
    if error_type in {"approval_required", "needs_human"}:
        return {
            "requirement": "human_required",
            "recommendedSurface": "native_app",
            "reasonCode": "approval_required",
            "fallback": "structured_summary",
        }

    if tool_name not in {"create_change_set", "create_undo_change_set", "get_change_set"}:
        return None
    source = data if isinstance(data, dict) else {}
    change_set = source.get("changeSet") if isinstance(source.get("changeSet"), dict) else source
    approval_state = str(change_set.get("approvalState") or "")
    if approval_state in {"awaiting_confirmation", "awaiting_agent_review", "needs_human"}:
        return {
            "requirement": "human_required",
            "recommendedSurface": "inline",
            "reasonCode": "approval_required",
            "fallback": "structured_summary",
        }
    return {
        "requirement": "none",
        "recommendedSurface": "headless",
        "reasonCode": "change_set_status",
        "fallback": "structured_summary",
    }


def _context_payload(context: CapabilityContext, data: Any | None) -> dict[str, Any]:
    source = data if isinstance(data, dict) else {}
    payload: dict[str, Any] = {}
    values = {
        "tenantId": context.tenant_id,
        "workspaceId": source.get("workspaceId") or context.workspace_id,
        "tableId": source.get("tableId"),
        "conversationId": source.get("conversationId") or context.conversation_id,
        "version": source.get("currentVersion") or source.get("snapshotVersion"),
    }
    for key, value in values.items():
        if value is not None:
            payload[key] = value
    return payload


def _result_data(value: Any) -> tuple[bool, Any | None, dict[str, Any] | None]:
    if isinstance(value, TableCommandResultV2):
        serialized = serialize_table_command_result(value)
        serialized.pop("ok", None)
        if value.ok:
            return True, serialized, None
        raw_error = value.error or {}
        error_type = str(raw_error.get("type") or value.type or "error")
        message = str(raw_error.get("message") or value.content or "tool call failed")
        details = {key: item for key, item in raw_error.items() if key not in {"type", "message"}}
        result_details = {
            key: serialized[key]
            for key in (
                "tableId",
                "workspaceId",
                "conversationId",
                "currentVersion",
                "previewId",
            )
            if key in serialized
        }
        change_set = serialized.get("changeSet")
        if isinstance(change_set, dict):
            result_details["changeSet"] = {
                key: change_set[key]
                for key in (
                    "changeSetId",
                    "tableId",
                    "status",
                    "approvalState",
                    "riskLevel",
                )
                if key in change_set
            }
        if result_details:
            details["result"] = result_details
        error = {
            "type": error_type,
            "message": message,
            "retryable": error_type in RETRYABLE_ERROR_TYPES,
        }
        if details:
            error["details"] = jsonable_encoder(details)
        return False, None, error
    return True, jsonable_encoder(value), None


def build_tool_envelope(
    *,
    tool_name: str,
    request_id: str,
    trace_id: str,
    context: CapabilityContext,
    value: Any | None = None,
    error: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if error is None:
        ok, data, normalized_error = _result_data(value)
    else:
        ok, data, normalized_error = False, None, jsonable_encoder(error)

    envelope: dict[str, Any] = {
        "ok": ok,
        "tool": tool_name,
        "requestId": request_id,
        "traceId": trace_id,
    }
    if data is not None:
        envelope["data"] = data
    if normalized_error is not None:
        envelope["error"] = normalized_error

    error_result = (
        normalized_error.get("details", {}).get("result")
        if isinstance(normalized_error, dict)
        and isinstance(normalized_error.get("details"), dict)
        else None
    )
    context_payload = _context_payload(context, data if data is not None else error_result)
    if context_payload:
        envelope["context"] = context_payload

    metered_payload = data if data is not None else normalized_error
    encoded_payload = json.dumps(
        metered_payload,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    envelope["usage"] = {"bytesReturned": len(encoded_payload)}

    error_type = (
        str(normalized_error.get("type") or "")
        if isinstance(normalized_error, dict)
        else None
    )
    interaction = _interaction_for(tool_name, data=data, error_type=error_type)
    if interaction is not None:
        envelope["interaction"] = interaction
    return envelope
