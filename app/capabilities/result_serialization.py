from __future__ import annotations

from typing import Any

from app.capabilities.results import TableCommandResultV2


def serialize_table_command_result(result: TableCommandResultV2) -> dict[str, Any]:
    """Project an application result into the stable v2 transport payload."""

    payload: dict[str, Any] = {
        "ok": result.ok,
        "type": result.type,
        "content": result.content,
    }
    if result.table_id is not None:
        payload["tableId"] = result.table_id
    if result.table is not None:
        payload["table"] = result.table
    if result.tables is not None:
        payload["tables"] = result.tables
        payload["count"] = len(result.tables)
    if result.history is not None:
        payload["history"] = result.history
        payload["historyCount"] = len(result.history)
    if result.preview is not None:
        payload["preview"] = result.preview
    if result.preview_ref is not None:
        payload["previewRef"] = result.preview_ref
        if result.preview_ref.get("previewId") is not None:
            payload["previewId"] = result.preview_ref.get("previewId")
        if result.preview_ref.get("summary") is not None:
            payload["previewSummary"] = result.preview_ref.get("summary")
        if result.preview_ref.get("window") is not None:
            payload["previewWindow"] = result.preview_ref.get("window")
    if result.applied_tx is not None:
        payload["appliedTx"] = result.applied_tx
    if result.current_version is not None:
        payload["currentVersion"] = result.current_version
    if result.workspace_id is not None:
        payload["workspaceId"] = result.workspace_id
    if result.conversation_id is not None:
        payload["conversationId"] = result.conversation_id
    if result.error:
        payload["error"] = result.error
    if result.extra:
        payload.update(result.extra)
    return payload
