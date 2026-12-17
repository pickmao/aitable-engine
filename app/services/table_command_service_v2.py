"""
app.services.table_command_service_v2 — v2 原型服务层
"""

from __future__ import annotations

import os
import uuid
from copy import deepcopy
from typing import Any

from app.capabilities.results import TableCommandResultV2
from app.expr import evaluate_table
from app.state.table_store import get_table as get_v1_table
from app.table_engine_v2 import (
    TableStoreV2,
    Transaction,
)
from app.services.workspace_service_v2 import (
    ensure_workspace_context_v2,
    resolve_existing_workspace_id_v2,
    switch_conversation_table_v2,
)
from app.services.table_access_v2 import (
    build_table_acl,
    normalize_user_list,
    require_table_read_access,
    require_table_write_access,
    resolve_table_role,
)
from app.services.table_store_provider_v2 import get_table_store_v2, reset_table_store_v2
from app.services.preview_store_v2 import validate_preview_for_apply_v2
from app.services.table_event_service_v2 import publish_table_updated_event_v2


# Compatibility aliases for callers that still import the historical private names.
_normalize_user_list = normalize_user_list
_build_acl = build_table_acl
_resolve_role = resolve_table_role
_require_read_access = require_table_read_access
_require_write_access = require_table_write_access


def _table_meta_from_state(state: dict[str, Any]) -> dict[str, Any]:
    table = state.get("table") if isinstance(state, dict) else {}
    if not isinstance(table, dict):
        table = {}
    meta = table.get("meta", {}) if isinstance(table.get("meta"), dict) else {}
    columns = table.get("columns", []) if isinstance(table.get("columns"), list) else []
    rows = table.get("rows", []) if isinstance(table.get("rows"), list) else []
    table_id = str(state.get("tableId") or "")
    source = state.get("source", {}) if isinstance(state.get("source"), dict) else {}
    return {
        "tableId": table_id,
        "workspaceId": str(source.get("workspaceId") or ""),
        "name": str(state.get("name") or meta.get("name") or table_id),
        "description": str(state.get("description") or meta.get("description") or ""),
        "owner": str(state.get("ownerKey") or ""),
        "rowCount": int(state.get("rowCount", len(rows))),
        "columnCount": int(state.get("columnCount", len(columns))),
        "version": table.get("version", state.get("version", 1)),
        "createdAt": state.get("createdAt", ""),
        "updatedAt": state.get("updatedAt", ""),
    }


def _matches_table_query(item: dict[str, Any], query: str) -> bool:
    if not query:
        return True
    haystack = " ".join(
        str(item.get(key, ""))
        for key in ("tableId", "name", "description", "owner")
    ).lower()
    return query.lower() in haystack


def _state_workspace_id(state: dict[str, Any]) -> str:
    source = state.get("source", {}) if isinstance(state, dict) else {}
    source = source if isinstance(source, dict) else {}
    return str(source.get("workspaceId") or "").strip()


def _matches_workspace(state: dict[str, Any], workspace_id: str | None) -> bool:
    if not workspace_id:
        return True
    state_workspace_id = _state_workspace_id(state)
    return bool(state_workspace_id) and state_workspace_id == workspace_id


def list_tables_v2(
    *,
    actor_user_id: str,
    query: str | None = None,
    limit: int = 20,
    offset: int = 0,
    workspace_id: str | None = None,
) -> TableCommandResultV2:
    requested_workspace_id = (workspace_id or "").strip()
    resolved_workspace_id = resolve_existing_workspace_id_v2(
        actor_user_id=actor_user_id,
        workspace_id=workspace_id,
    )
    if requested_workspace_id and resolved_workspace_id is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            workspace_id=requested_workspace_id,
            content="workspace not found or not accessible",
            error={
                "type": "not_found",
                "message": "workspace not found or not accessible",
                "statusCode": 404,
            },
        )
    bounded_limit = int(limit)
    bounded_offset = int(offset)
    if bounded_limit < 1 or bounded_limit > 100:
        return TableCommandResultV2(
            ok=False,
            type="error",
            workspace_id=resolved_workspace_id,
            content="limit must be between 1 and 100",
            error={
                "type": "invalid_tool_input",
                "message": "limit must be between 1 and 100",
                "statusCode": 422,
            },
        )
    if bounded_offset < 0:
        return TableCommandResultV2(
            ok=False,
            type="error",
            workspace_id=resolved_workspace_id,
            content="offset must be non-negative",
            error={
                "type": "invalid_tool_input",
                "message": "offset must be non-negative",
                "statusCode": 422,
            },
        )
    if resolved_workspace_id is None:
        return TableCommandResultV2(
            ok=True,
            type="tables",
            tables=[],
            content="ok",
            extra={
                "total": 0,
                "offset": bounded_offset,
                "limit": bounded_limit,
                "hasMore": False,
                "nextOffset": None,
            },
        )
    # Page through workspace metadata before applying caller pagination. ACL and
    # keyword filtering must precede the public offset; no global 500-table cap.
    def metadata_pages():
        scan_offset = 0
        while True:
            batch = get_table_store_v2().list_table_metadata(
                limit=200, offset=scan_offset, workspace_id=resolved_workspace_id,
            )
            yield from batch
            if len(batch) < 200:
                break
            scan_offset += len(batch)
    raw_states = metadata_pages()
    normalized_query = (query or "").strip()
    tables: list[dict[str, Any]] = []
    for state in raw_states:
        if _require_read_access(state, actor_user_id) is not None:
            continue
        if not _matches_workspace(state, resolved_workspace_id):
            continue
        item = _table_meta_from_state(state)
        if not _matches_table_query(item, normalized_query):
            continue
        tables.append(item)
    total = len(tables)
    page = tables[bounded_offset : bounded_offset + bounded_limit]
    return TableCommandResultV2(
        ok=True,
        type="tables",
        tables=page,
        workspace_id=resolved_workspace_id,
        content="ok",
        extra={
            "total": total,
            "offset": bounded_offset,
            "limit": bounded_limit,
            "hasMore": bounded_offset + len(page) < total,
            "nextOffset": (
                bounded_offset + len(page)
                if bounded_offset + len(page) < total
                else None
            ),
        },
    )


def bootstrap_table_v2(
    *,
    table: dict[str, Any] | None = None,
    source_table_id: str | None = None,
    table_id: str | None = None,
    owner_user_id: str,
    access_control: dict[str, Any] | None = None,
    workspace_id: str | None = None,
    source_metadata: dict[str, Any] | None = None,
    overwrite: bool = True,
) -> TableCommandResultV2:
    context = ensure_workspace_context_v2(
        actor_user_id=owner_user_id,
        workspace_id=workspace_id,
    )
    resolved_workspace_id = context["workspaceId"]
    if (os.getenv("AITABLE_DEPLOYMENT_MODE") or "single_user").strip().lower() == "saas":
        from app.services.collaboration_service_v2 import require_workspace_role_v2

        require_workspace_role_v2(
            resolved_workspace_id,
            owner_user_id,
            {"owner", "editor"},
        )
    target_table = table
    if target_table is None and source_table_id:
        target_table = get_v1_table(source_table_id)

    if target_table is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content="缺少初始化表格数据",
            error={"type": "error", "message": "请提供 table 或 sourceTableId"},
        )

    store = get_table_store_v2()
    new_table_id = table_id or store.gen_table_id()
    source_payload = {
        **(source_metadata if isinstance(source_metadata, dict) else {}),
        "acl": _build_acl(owner_user_id, access_control),
        "workspaceId": resolved_workspace_id,
    }
    store.save_initial_table(
        new_table_id,
        target_table,
        owner_key=owner_user_id,
        source=source_payload,
        **({} if overwrite else {"overwrite": False}),
    )
    if not overwrite:
        metadata = store.get_table_metadata(new_table_id) or {}
        if metadata.get("ownerKey") != owner_user_id or not _matches_workspace(metadata, resolved_workspace_id):
            return TableCommandResultV2(
                ok=False,
                type="error",
                content="表格 ID 已在其他工作区使用",
                error={"type": "conflict", "message": "This table ID already belongs to another workspace", "statusCode": 409},
            )
    saved_table = store.get_table(new_table_id)

    return TableCommandResultV2(
        ok=True,
        type="table",
        table_id=new_table_id,
        table=evaluate_table(saved_table) if saved_table else None,
        current_version=(saved_table or {}).get("version"),
        workspace_id=resolved_workspace_id,
        content="v2 表格已初始化",
    )


def switch_table_v2(
    table_id: str,
    *,
    actor_user_id: str,
    workspace_id: str | None = None,
    conversation_id: str | None = None,
) -> TableCommandResultV2:
    result = get_table_v2(table_id, actor_user_id=actor_user_id)
    if not result.ok:
        return result
    state = get_table_store_v2().get_table_metadata(table_id)
    if state is not None and not _matches_workspace(
        state,
        ensure_workspace_context_v2(
            actor_user_id=actor_user_id,
            workspace_id=workspace_id,
            conversation_id=conversation_id,
        )["workspaceId"],
    ):
        return TableCommandResultV2(
            ok=False,
            type="error",
            content="当前 workspace 中不存在该表",
            error={"type": "not_found", "message": "当前 workspace 中不存在该表"},
        )
    context = switch_conversation_table_v2(
        actor_user_id=actor_user_id,
        workspace_id=workspace_id,
        conversation_id=conversation_id,
        table_id=table_id,
    )
    return TableCommandResultV2(
        ok=True,
        type="table_event",
        table_id=table_id,
        table=result.table,
        workspace_id=context["workspaceId"],
        conversation_id=context["conversationId"],
        content="switch table",
    )


def delete_table_v2(
    table_id: str,
    *,
    actor_user_id: str,
    confirmation_name: str,
    workspace_id: str | None = None,
    conversation_id: str | None = None,
) -> TableCommandResultV2:
    store = get_table_store_v2()
    state = store.get_table_metadata(table_id)
    if state is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content="表格不存在",
            error={"type": "not_found", "message": "表格不存在", "statusCode": 404},
        )

    context = ensure_workspace_context_v2(
        actor_user_id=actor_user_id,
        workspace_id=workspace_id,
        conversation_id=conversation_id,
    )
    resolved_workspace_id = context["workspaceId"]
    if not _matches_workspace(state, resolved_workspace_id):
        return TableCommandResultV2(
            ok=False,
            type="error",
            content="当前 workspace 中不存在该表",
            error={
                "type": "not_found",
                "message": "当前 workspace 中不存在该表",
                "statusCode": 404,
            },
        )
    from app.services.collaboration_service_v2 import resolve_workspace_role_v2

    if resolve_workspace_role_v2(resolved_workspace_id, actor_user_id) != "owner":
        return TableCommandResultV2(
            ok=False,
            type="error",
            content="只有工作区所有者可以删除表格",
            error={
                "type": "permission_denied",
                "message": "只有工作区所有者可以删除表格",
                "statusCode": 403,
            },
        )

    table = store.get_table(table_id) or {}
    meta = table.get("meta") if isinstance(table.get("meta"), dict) else {}
    expected_name = str(meta.get("name") or table_id).strip()
    if confirmation_name.strip() != expected_name:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content="表格名称确认不匹配",
            error={
                "type": "confirmation_mismatch",
                "message": "表格名称确认不匹配",
                "statusCode": 422,
            },
        )

    if not store.delete_table(table_id):
        return TableCommandResultV2(
            ok=False,
            type="error",
            content="表格删除失败",
            error={"type": "delete_failed", "message": "表格删除失败", "statusCode": 409},
        )

    from app.services.collaboration_store_v2 import get_collaboration_store_v2
    from app.services.table_resource_cleanup_v2 import cleanup_table_resources_v2
    from app.services.workspace_service_v2 import get_workspace_store_v2

    cleanup = cleanup_table_resources_v2(table_id)
    get_collaboration_store_v2().delete_table_lease(table_id)
    workspace_store = get_workspace_store_v2()
    workspace_store.clear_active_table(table_id)

    next_table = None
    for candidate in store.list_table_metadata(limit=500):
        if not _matches_workspace(candidate, resolved_workspace_id):
            continue
        if _require_read_access(candidate, actor_user_id) is not None:
            continue
        next_table = _table_meta_from_state(candidate)
        break
    if next_table:
        switch_context = switch_conversation_table_v2(
            actor_user_id=actor_user_id,
            workspace_id=resolved_workspace_id,
            conversation_id=context["conversationId"],
            table_id=next_table["tableId"],
        )
        resolved_conversation_id = switch_context["conversationId"]
    else:
        resolved_conversation_id = context["conversationId"]

    return TableCommandResultV2(
        ok=True,
        type="table_event",
        table_id=table_id,
        workspace_id=resolved_workspace_id,
        conversation_id=resolved_conversation_id,
        content="table deleted",
        extra={
            "action": "deleted",
            "deletedTableId": table_id,
            "deletedTableName": expected_name,
            "deletedResources": cleanup,
            "nextTableId": (next_table or {}).get("tableId"),
            "nextTableName": (next_table or {}).get("name"),
        },
    )


def get_table_v2(table_id: str, *, actor_user_id: str) -> TableCommandResultV2:
    store = get_table_store_v2()
    state = store.get_table_metadata(table_id)
    if state is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content=f"表格不存在: {table_id}",
            error={"type": "error", "message": f"表格不存在: {table_id}"},
        )
    denied = _require_read_access(state, actor_user_id)
    if denied is not None:
        return denied
    table = store.get_table(table_id)
    if table is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content=f"表格不存在: {table_id}",
            error={"type": "error", "message": f"表格不存在: {table_id}"},
        )

    return TableCommandResultV2(
        ok=True,
        type="table",
        table_id=table_id,
        table=evaluate_table(table),
        current_version=table.get("version"),
        content="ok",
    )


def get_table_version_v2(table_id: str, *, actor_user_id: str) -> TableCommandResultV2:
    state = get_table_store_v2().get_table_metadata(table_id)
    if state is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content=f"表格不存在: {table_id}",
            error={"type": "error", "message": f"表格不存在: {table_id}"},
        )
    denied = _require_read_access(state, actor_user_id)
    if denied is not None:
        return denied
    return TableCommandResultV2(
        ok=True,
        type="table_version",
        table_id=table_id,
        current_version=int(state.get("version", 1)),
        workspace_id=_state_workspace_id(state) or None,
        content="ok",
        extra={"updatedAt": state.get("updatedAt", "")},
    )


def get_history_v2(table_id: str, *, actor_user_id: str) -> TableCommandResultV2:
    store = get_table_store_v2()
    state = store.get_table_metadata(table_id)
    if state is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content=f"表格不存在: {table_id}",
            error={"type": "error", "message": f"表格不存在: {table_id}"},
        )
    denied = _require_read_access(state, actor_user_id)
    if denied is not None:
        return denied
    history = []
    for raw_item in store.get_history(table_id):
        item = deepcopy(raw_item) if isinstance(raw_item, dict) else {}
        original_tx = item.get("original_tx") if isinstance(item.get("original_tx"), dict) else {}
        meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
        try:
            applied_version = int(original_tx.get("base_version")) + 1
        except (TypeError, ValueError):
            applied_version = None
        item["actorUserId"] = str(meta.get("user_id") or "")
        item["changeSetId"] = str(meta.get("change_set_id") or "")
        item["appliedVersion"] = applied_version
        history.append(item)
    return TableCommandResultV2(
        ok=True,
        type="history",
        table_id=table_id,
        history=history,
        current_version=state.get("version"),
        content="ok",
    )


def replay_table_v2(table_id: str, *, actor_user_id: str) -> TableCommandResultV2:
    store = get_table_store_v2()
    state = store.get_table_metadata(table_id)
    if state is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content=f"表格不存在: {table_id}",
            error={"type": "error", "message": f"表格不存在: {table_id}"},
        )
    denied = _require_read_access(state, actor_user_id)
    if denied is not None:
        return denied
    replayed_table = store.replay_table(table_id)
    if replayed_table is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            table_id=table_id,
            content="无法从 history 重建表格",
            current_version=state.get("version"),
            error={"type": "error", "message": "无法从 history 重建表格"},
        )

    current_table = store.get_table(table_id)
    matches_current = replayed_table == current_table
    content = "history 重建成功，且与当前状态一致" if matches_current else "history 重建成功，但与当前状态不一致"

    return TableCommandResultV2(
        ok=True,
        type="table",
        table_id=table_id,
        table=evaluate_table(replayed_table),
        current_version=replayed_table.get("version"),
        content=content,
        extra={"matchesCurrent": matches_current},
    )


def build_transaction_v2(
    *,
    current_version: int,
    ops: list[dict[str, Any]],
    actor_user_id: str,
    tx_id: str | None = None,
    base_version: int | None = None,
    read_set: list[str] | None = None,
    meta: dict[str, Any] | None = None,
) -> Transaction:
    return Transaction.from_dict({
        "id": tx_id or f"txv2_{uuid.uuid4().hex[:8]}",
        "base_version": base_version if base_version is not None else current_version,
        "ops": ops,
        "read_set": read_set or [],
        "meta": {
            **(meta or {}),
            "user_id": actor_user_id,
        },
    })


def validate_source_table_versions_v2(
    *,
    actor_user_id: str,
    meta: dict[str, Any] | None,
) -> TableCommandResultV2 | None:
    raw_versions = (meta or {}).get("sourceTableVersions")
    if raw_versions is None:
        return None
    if not isinstance(raw_versions, dict):
        return TableCommandResultV2(
            ok=False,
            type="error",
            content="meta.sourceTableVersions must be an object.",
            error={
                "type": "source_version_validation",
                "message": "meta.sourceTableVersions must be an object.",
                "statusCode": 400,
            },
        )

    store = get_table_store_v2()
    for source_table_id, expected_version_raw in raw_versions.items():
        source_table_id = str(source_table_id or "").strip()
        try:
            expected_version = int(expected_version_raw)
        except (TypeError, ValueError):
            return TableCommandResultV2(
                ok=False,
                type="error",
                content=f"Invalid source version for {source_table_id or '<empty>'}.",
                error={
                    "type": "source_version_validation",
                    "message": f"Invalid source version for {source_table_id or '<empty>'}.",
                    "statusCode": 400,
                },
            )
        state = store.get_table_metadata(source_table_id)
        if state is None:
            return TableCommandResultV2(
                ok=False,
                type="conflict",
                content=f"Source table no longer exists: {source_table_id}",
                error={
                    "type": "source_version_conflict",
                    "message": f"Source table no longer exists: {source_table_id}",
                    "statusCode": 409,
                    "detail": {
                        "sourceTableId": source_table_id,
                        "expectedVersion": expected_version,
                        "currentVersion": None,
                    },
                },
            )
        denied = _require_read_access(state, actor_user_id)
        if denied is not None:
            return denied
        current_version = int(state.get("version", 1))
        if current_version != expected_version:
            return TableCommandResultV2(
                ok=False,
                type="conflict",
                content=(
                    f"Source table {source_table_id} changed from version "
                    f"{expected_version} to {current_version}."
                ),
                current_version=current_version,
                error={
                    "type": "source_version_conflict",
                    "message": (
                        f"Source table {source_table_id} changed from version "
                        f"{expected_version} to {current_version}."
                    ),
                    "statusCode": 409,
                    "detail": {
                        "sourceTableId": source_table_id,
                        "expectedVersion": expected_version,
                        "currentVersion": current_version,
                    },
                },
            )
    return None


def execute_table_transaction_v2(
    *,
    window_index: int | None = None,
    table_id: str,
    ops: list[dict[str, Any]],
    actor_user_id: str,
    tx_id: str | None = None,
    base_version: int | None = None,
    read_set: list[str] | None = None,
    meta: dict[str, Any] | None = None,
    preview_id: str | None = None,
) -> TableCommandResultV2:
    if preview_id:
        preview_error = validate_preview_for_apply_v2(
            preview_id=preview_id,
            table_id=table_id,
            actor_user_id=actor_user_id,
            ops=ops,
            tx_id=tx_id,
            base_version=base_version,
        )
        if preview_error is not None:
            return TableCommandResultV2(
                ok=False,
                type="conflict",
                content=preview_error["message"],
                error=preview_error,
            )
    source_version_error = validate_source_table_versions_v2(
        actor_user_id=actor_user_id,
        meta=meta,
    )
    if source_version_error is not None:
        return source_version_error
    store = get_table_store_v2()
    state = store.get_table_metadata(table_id)
    if state is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content=f"表格不存在: {table_id}",
            error={"type": "error", "message": f"表格不存在: {table_id}"},
        )
    denied = _require_write_access(state, actor_user_id)
    if denied is not None:
        return denied
    current_version = int(state.get("version", 1))
    tx = build_transaction_v2(
        current_version=current_version,
        ops=ops,
        actor_user_id=actor_user_id,
        tx_id=tx_id,
        base_version=base_version,
        read_set=read_set,
        meta=meta,
    )

    result = (store.apply_row_slice(table_id, tx, window_index)
              if window_index is not None else store.apply_transaction(table_id, tx))
    if not result.ok:
        error = result.error or {}
        return TableCommandResultV2(
            ok=False,
            type=error.get("type", "error"),
            content=error.get("message", "操作失败"),
            current_version=current_version,
            error=error,
        )

    updated_table = result.document.to_dict() if result.document is not None else None
    latest_version = updated_table.get("version") if updated_table else current_version
    applied_tx = result.applied_tx.to_dict() if result.applied_tx else None
    publish_table_updated_event_v2(
        table_id=table_id,
        table_version=latest_version,
        actor_user_id=actor_user_id,
        ops=ops,
        transaction_id=(applied_tx or {}).get("id") or tx.id,
        meta=meta,
    )
    return TableCommandResultV2(
        ok=True,
        type="table",
        table_id=table_id,
        table=evaluate_table(updated_table) if updated_table and window_index is None else None,
        applied_tx=applied_tx,
        current_version=latest_version,
        content="v2 事务执行成功",
    )


def undo_last_transaction_v2(
    *,
    table_id: str,
    actor_user_id: str,
    tx_id: str | None = None,
) -> TableCommandResultV2:
    store = get_table_store_v2()
    state = store.get_table_metadata(table_id)
    if state is None:
        return TableCommandResultV2(
            ok=False,
            type="error",
            content=f"表格不存在: {table_id}",
            error={"type": "error", "message": f"表格不存在: {table_id}"},
        )
    denied = _require_write_access(state, actor_user_id)
    if denied is not None:
        return denied
    latest = store.get_latest_history(table_id)
    if latest is not None:
        original_tx = (
            latest.get("original_tx")
            if isinstance(latest.get("original_tx"), dict)
            else {}
        )
        tx_meta = (
            original_tx.get("meta")
            if isinstance(original_tx.get("meta"), dict)
            else {}
        )
        original_actor = str(tx_meta.get("user_id") or "").strip()
        actor_role = _resolve_role(state, actor_user_id)
        if actor_role != "owner" and original_actor != actor_user_id:
            return TableCommandResultV2(
                ok=False,
                type="error",
                content="Only the transaction author or table owner may undo this change.",
                current_version=state.get("version"),
                error={
                    "type": "undo_not_authorized",
                    "message": (
                        "Only the transaction author or table owner may undo this change."
                    ),
                    "statusCode": 403,
                    "detail": {
                        "transactionActorUserId": original_actor or None,
                        "actorRole": actor_role,
                    },
                },
            )
    result = store.undo_last(table_id, tx_id=tx_id)
    if not result.ok:
        error = result.error or {}
        return TableCommandResultV2(
            ok=False,
            type=error.get("type", "error"),
            content=error.get("message", "撤销失败"),
            current_version=state.get("version"),
            error=error,
        )

    updated_table = result.document.to_dict() if result.document is not None else None
    latest_version = updated_table.get("version") if updated_table else state.get("version")
    applied_tx = result.applied_tx.to_dict() if result.applied_tx else None
    original_tx = (
        (applied_tx or {}).get("original_tx")
        if isinstance((applied_tx or {}).get("original_tx"), dict)
        else {}
    )
    publish_table_updated_event_v2(
        table_id=table_id,
        table_version=latest_version,
        actor_user_id=actor_user_id,
        ops=original_tx.get("ops") if isinstance(original_tx.get("ops"), list) else [],
        transaction_id=(applied_tx or {}).get("id") or tx_id,
        meta={"source": "undo"},
    )
    return TableCommandResultV2(
        ok=True,
        type="table",
        table_id=table_id,
        table=evaluate_table(updated_table) if updated_table else None,
        applied_tx=applied_tx,
        current_version=latest_version,
        content="v2 undo 执行成功",
    )
