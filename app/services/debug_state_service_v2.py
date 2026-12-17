from __future__ import annotations

import time
from copy import deepcopy
from typing import Any

from app.services.preview_store_v2 import get_preview_store_v2
from app.services.table_command_service_v2 import get_table_v2, list_tables_v2
from app.services.workspace_service_v2 import (
    ensure_workspace_context_v2,
    get_workspace_store_v2,
)


MAX_TRACE_RECORDS_PER_CONVERSATION = 20


class InMemoryAgentTraceStoreV2:
    def __init__(self) -> None:
        self._records: dict[str, list[dict[str, Any]]] = {}

    def append(self, *, conversation_id: str, record: dict[str, Any]) -> dict[str, Any]:
        records = self._records.setdefault(conversation_id, [])
        stored = deepcopy(record)
        records.append(stored)
        if len(records) > MAX_TRACE_RECORDS_PER_CONVERSATION:
            del records[: len(records) - MAX_TRACE_RECORDS_PER_CONVERSATION]
        return deepcopy(stored)

    def list(self, conversation_id: str) -> list[dict[str, Any]]:
        return deepcopy(self._records.get(conversation_id, []))

    def clear(self) -> None:
        self._records.clear()


_agent_trace_store_v2 = InMemoryAgentTraceStoreV2()


def get_agent_trace_store_v2() -> InMemoryAgentTraceStoreV2:
    return _agent_trace_store_v2


def reset_agent_trace_store_v2(
    store: InMemoryAgentTraceStoreV2 | None = None,
) -> InMemoryAgentTraceStoreV2:
    global _agent_trace_store_v2
    _agent_trace_store_v2 = store or InMemoryAgentTraceStoreV2()
    return _agent_trace_store_v2


def record_agent_trace_v2(
    *,
    actor_user_id: str,
    workspace_id: str | None,
    conversation_id: str | None,
    table_id: str,
    user_input: str,
    result: dict[str, Any],
) -> dict[str, Any] | None:
    if not conversation_id:
        return None
    record = {
        "traceId": f"trace_{int(time.time() * 1000)}",
        "createdAt": time.time(),
        "actorUserId": actor_user_id,
        "workspaceId": workspace_id,
        "conversationId": conversation_id,
        "tableId": table_id,
        "userInput": user_input,
        "reply": result.get("reply"),
        "events": deepcopy(result.get("events") or []),
        "toolTrace": deepcopy(result.get("intermediateSteps") or []),
        "transactionTableId": result.get("transactionTableId"),
        "hasTransaction": result.get("transaction") is not None,
        "hasPreview": result.get("preview") is not None,
    }
    return get_agent_trace_store_v2().append(
        conversation_id=conversation_id,
        record=record,
    )


def get_debug_workspace_state_v2(
    *,
    actor_user_id: str,
    workspace_id: str,
    conversation_id: str | None = None,
) -> dict[str, Any]:
    context = ensure_workspace_context_v2(
        actor_user_id=actor_user_id,
        workspace_id=workspace_id,
        conversation_id=conversation_id,
    )
    workspace = context.get("workspace") or get_workspace_store_v2().get_workspace(workspace_id)
    conversation = context.get("conversation")
    table_result = list_tables_v2(
        actor_user_id=actor_user_id,
        workspace_id=context["workspaceId"],
        limit=100,
    )
    tables = table_result.tables or []
    active_table_id = context.get("activeTableId")
    active_table = None
    if active_table_id:
        active_result = get_table_v2(active_table_id, actor_user_id=actor_user_id)
        if active_result.ok:
            table = active_result.table or {}
            active_table = {
                "tableId": active_table_id,
                "name": (table.get("meta") or {}).get("name") or active_table_id,
                "version": table.get("version"),
                "rowCount": len(table.get("rows") or []),
                "columnCount": len(table.get("columns") or []),
            }

    return {
        "ok": True,
        "type": "debug_workspace_state",
        "workspaceId": context["workspaceId"],
        "conversationId": context["conversationId"],
        "workspace": workspace,
        "conversation": conversation,
        "activeTableId": active_table_id,
        "activeTable": active_table,
        "tables": tables,
        "tableCount": len(tables),
        "traceCount": len(get_agent_trace_store_v2().list(context["conversationId"])),
    }


def get_debug_conversation_trace_v2(
    *,
    actor_user_id: str,
    conversation_id: str,
) -> dict[str, Any]:
    conversation = get_workspace_store_v2().get_conversation(conversation_id)
    traces = [
        record
        for record in get_agent_trace_store_v2().list(conversation_id)
        if record.get("actorUserId") == actor_user_id
    ]
    return {
        "ok": True,
        "type": "debug_conversation_trace",
        "conversationId": conversation_id,
        "conversation": conversation,
        "traceCount": len(traces),
        "traces": traces,
        "latestTrace": traces[-1] if traces else None,
    }


def get_debug_preview_diff_v2(
    *,
    actor_user_id: str,
    preview_id: str,
    table_id: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> dict[str, Any]:
    record = get_preview_store_v2().get(preview_id)
    if record is None:
        return {
            "ok": False,
            "type": "error",
            "error": {"type": "not_found", "message": f"preview not found: {preview_id}"},
        }
    if record.get("actorUserId") != actor_user_id:
        return {
            "ok": False,
            "type": "error",
            "error": {
                "type": "permission_denied",
                "message": "current user cannot read this preview",
                "statusCode": 403,
            },
        }
    resolved_table_id = table_id
    if not resolved_table_id:
        tables = record.get("tables") or {}
        resolved_table_id = next(iter(tables.keys()), "")
    page = get_preview_store_v2().get_page(
        preview_id=preview_id,
        table_id=resolved_table_id,
        offset=offset,
        limit=limit,
    )
    if page is None:
        return {
            "ok": False,
            "type": "error",
            "error": {"type": "not_found", "message": f"preview table not found: {resolved_table_id}"},
        }
    return {
        "ok": True,
        "type": "debug_preview_diff",
        "previewId": preview_id,
        "summary": record.get("summary"),
        "page": page,
        "expiresAt": record.get("expiresAt"),
    }
