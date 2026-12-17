"""
app.services.workspace_service_v2 — workspace/conversation registry service.

This service owns product-level workspace state. The table engine stays scoped to
single-table transactions and does not know about workspace or conversation.
"""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path
from threading import Lock
from typing import Any

from app.services.workspace_store_base_v2 import WorkspaceRegistryStoreV2
from app.services.workspace_store_memory_v2 import InMemoryWorkspaceRegistryStoreV2
from app.services.workspace_store_postgres_v2 import PostgresWorkspaceRegistryStoreV2
from app.services.workspace_store_sqlite_v2 import SqliteWorkspaceRegistryStoreV2
from app.table_engine_v2.store import DEFAULT_SQLITE_DB_PATH


def _now_sql() -> str:
    return "CURRENT_TIMESTAMP"


def _safe_user_suffix(user_id: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9_]+", "_", user_id.strip())
    return value[:48] or "anonymous"


def default_workspace_id_for_user(user_id: str) -> str:
    return f"ws_default_{_safe_user_suffix(user_id)}"


def default_conversation_id_for_user(user_id: str) -> str:
    return f"conv_default_{_safe_user_suffix(user_id)}"


def default_conversation_id_for_workspace(user_id: str, workspace_id: str) -> str:
    if workspace_id == default_workspace_id_for_user(user_id):
        return default_conversation_id_for_user(user_id)
    return f"conv_{_safe_user_suffix(user_id)}_{_safe_user_suffix(workspace_id)}"










def _default_workspace_db_path() -> str:
    configured = (os.getenv("WORKSPACE_V2_SQLITE_PATH") or "").strip()
    if configured:
        return configured
    table_path = Path(os.getenv("TABLE_V2_SQLITE_PATH") or str(DEFAULT_SQLITE_DB_PATH))
    return str(table_path.with_name("workspace_v2.sqlite3"))


def _build_workspace_store_v2() -> WorkspaceRegistryStoreV2:
    from app.developer.storage import get_custom_store

    custom_store = get_custom_store("workspace")
    if custom_store is not None:
        return custom_store

    backend = (os.getenv("WORKSPACE_V2_STORE_BACKEND") or "").strip().lower()
    if not backend:
        table_backend = (os.getenv("TABLE_V2_STORE_BACKEND") or "").strip().lower()
        if (
            table_backend == "postgres"
            or os.getenv("TABLE_V2_POSTGRES_DSN")
            or os.getenv("TABLE_V2_POSTGRES_HOST")
        ):
            backend = "postgres"
        else:
            backend = "sqlite"
    if backend == "memory":
        return InMemoryWorkspaceRegistryStoreV2()
    if backend == "postgres":
        dsn = (os.getenv("WORKSPACE_V2_POSTGRES_DSN") or "").strip()
        dsn = dsn or (os.getenv("TABLE_V2_POSTGRES_DSN") or "").strip()
        if dsn:
            return PostgresWorkspaceRegistryStoreV2(dsn=dsn)
        connect_kwargs = {
            "host": os.getenv("WORKSPACE_V2_POSTGRES_HOST")
            or os.getenv("TABLE_V2_POSTGRES_HOST", "127.0.0.1"),
            "port": int(
                os.getenv("WORKSPACE_V2_POSTGRES_PORT")
                or os.getenv("TABLE_V2_POSTGRES_PORT", "5432")
            ),
            "dbname": os.getenv("WORKSPACE_V2_POSTGRES_DB")
            or os.getenv("TABLE_V2_POSTGRES_DB", "postgres"),
            "user": os.getenv("WORKSPACE_V2_POSTGRES_USER")
            or os.getenv("TABLE_V2_POSTGRES_USER", "postgres"),
            "password": os.getenv("WORKSPACE_V2_POSTGRES_PASSWORD")
            or os.getenv("TABLE_V2_POSTGRES_PASSWORD", ""),
        }
        return PostgresWorkspaceRegistryStoreV2(connect_kwargs=connect_kwargs)
    return SqliteWorkspaceRegistryStoreV2(_default_workspace_db_path())


_workspace_store_v2: WorkspaceRegistryStoreV2 | None = None
_workspace_store_v2_lock = Lock()


def get_workspace_store_v2() -> WorkspaceRegistryStoreV2:
    from app.developer.storage import get_custom_store

    custom_store = get_custom_store("workspace")
    if custom_store is not None:
        return custom_store

    global _workspace_store_v2
    if _workspace_store_v2 is None:
        with _workspace_store_v2_lock:
            if _workspace_store_v2 is None:
                _workspace_store_v2 = _build_workspace_store_v2()
    return _workspace_store_v2


def reset_workspace_store_v2(
    store: WorkspaceRegistryStoreV2 | None = None,
) -> WorkspaceRegistryStoreV2:
    global _workspace_store_v2
    with _workspace_store_v2_lock:
        _workspace_store_v2 = store or _build_workspace_store_v2()
        return _workspace_store_v2


def _preferred_existing_workspace_id(actor_user_id: str) -> str | None:
    from app.services.collaboration_store_v2 import get_collaboration_store_v2

    default_workspace_id = default_workspace_id_for_user(actor_user_id)
    default_workspace = get_workspace_store_v2().get_workspace(default_workspace_id)
    if default_workspace is not None:
        return default_workspace_id

    owned = get_workspace_store_v2().list_workspaces(
        owner_user_id=actor_user_id,
        limit=100,
    )
    if owned:
        return str(owned[0].get("workspaceId") or "") or None

    for member_workspace_id in get_collaboration_store_v2().list_workspace_ids_for_user(actor_user_id):
        if get_workspace_store_v2().get_workspace(member_workspace_id) is not None:
            return member_workspace_id
    return None


def resolve_existing_workspace_id_v2(
    *,
    actor_user_id: str,
    workspace_id: str | None = None,
) -> str | None:
    """Resolve an accessible workspace without creating workspace or conversation state."""
    from app.services.collaboration_service_v2 import resolve_workspace_role_v2

    requested_workspace_id = (workspace_id or "").strip()
    resolved_workspace_id = requested_workspace_id or _preferred_existing_workspace_id(
        actor_user_id,
    )
    if not resolved_workspace_id:
        return None
    workspace = get_workspace_store_v2().get_workspace(resolved_workspace_id)
    if workspace is None:
        return None
    role = resolve_workspace_role_v2(resolved_workspace_id, actor_user_id)
    is_owner = str(workspace.get("ownerUserId") or "") == actor_user_id
    if role is None and not is_owner:
        return None
    return resolved_workspace_id


def ensure_workspace_context_v2(
    *,
    actor_user_id: str,
    workspace_id: str | None = None,
    conversation_id: str | None = None,
    active_table_id: str | None = None,
) -> dict[str, Any]:
    requested_workspace_id = (workspace_id or "").strip()
    resolved_workspace_id = requested_workspace_id or _preferred_existing_workspace_id(
        actor_user_id,
    ) or default_workspace_id_for_user(actor_user_id)
    resolved_conversation_id = (
        (conversation_id or "").strip()
        or default_conversation_id_for_workspace(actor_user_id, resolved_workspace_id)
    )
    workspace = get_workspace_store_v2().get_workspace(resolved_workspace_id)
    if workspace is None:
        workspace = get_workspace_store_v2().ensure_workspace(
            workspace_id=resolved_workspace_id,
            owner_user_id=actor_user_id,
            name="Default Workspace" if resolved_workspace_id.startswith("ws_default_") else resolved_workspace_id,
        )
    from app.services.collaboration_service_v2 import (
        CollaborationError,
        ensure_workspace_owner_membership_v2,
        resolve_workspace_role_v2,
    )

    ensure_workspace_owner_membership_v2(workspace)
    if (
        resolve_workspace_role_v2(resolved_workspace_id, actor_user_id) is None
        and (os.getenv("AITABLE_DEPLOYMENT_MODE") or "single_user").strip().lower() == "saas"
    ):
        raise CollaborationError(
            "You are not a member of this workspace.",
            error_type="permission_denied",
            status_code=403,
        )
    existing_conversation = get_workspace_store_v2().get_conversation(resolved_conversation_id)
    if existing_conversation is not None and (
        existing_conversation.get("workspaceId") != resolved_workspace_id
        or existing_conversation.get("ownerUserId") != actor_user_id
    ):
        resolved_conversation_id = default_conversation_id_for_workspace(
            actor_user_id,
            resolved_workspace_id,
        )
    conversation = get_workspace_store_v2().ensure_conversation(
        conversation_id=resolved_conversation_id,
        workspace_id=resolved_workspace_id,
        owner_user_id=actor_user_id,
        active_table_id=active_table_id,
    )
    return {
        "workspace": workspace,
        "conversation": conversation,
        "workspaceId": resolved_workspace_id,
        "conversationId": resolved_conversation_id,
        "activeTableId": conversation.get("activeTableId") or active_table_id,
    }


def list_workspaces_v2(
    *,
    actor_user_id: str,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    default_workspace_id = default_workspace_id_for_user(actor_user_id)
    from app.services.collaboration_service_v2 import (
        resolve_workspace_role_v2,
    )
    from app.services.collaboration_store_v2 import get_collaboration_store_v2

    bounded_limit = int(limit)
    bounded_offset = int(offset)
    if bounded_limit < 1 or bounded_limit > 100:
        from app.services.collaboration_service_v2 import CollaborationError

        raise CollaborationError(
            "limit must be between 1 and 100",
            error_type="invalid_tool_input",
            status_code=422,
        )
    if bounded_offset < 0:
        from app.services.collaboration_service_v2 import CollaborationError

        raise CollaborationError(
            "offset must be non-negative",
            error_type="invalid_tool_input",
            status_code=422,
        )
    owned_workspaces = []
    scan_offset = 0
    while True:
        batch = get_workspace_store_v2().list_workspaces(
            owner_user_id=actor_user_id, limit=100, offset=scan_offset,
        )
        owned_workspaces.extend(batch)
        if len(batch) < 100:
            break
        scan_offset += len(batch)
    by_id = {str(item.get("workspaceId") or ""): item for item in owned_workspaces}
    for member_workspace_id in get_collaboration_store_v2().list_workspace_ids_for_user(actor_user_id):
        if member_workspace_id in by_id:
            continue
        workspace = get_workspace_store_v2().get_workspace(member_workspace_id)
        if workspace is not None:
            by_id[member_workspace_id] = workspace
    workspaces = []
    for item in by_id.values():
        role = resolve_workspace_role_v2(str(item.get("workspaceId") or ""), actor_user_id)
        if role is None and str(item.get("ownerUserId") or "") == actor_user_id:
            role = "owner"
        if role:
            workspaces.append({**item, "role": role, "collaborationMode": "single_writer"})
    workspaces.sort(
        key=lambda item: (item.get("updatedAt") or "", item.get("workspaceId") or ""),
        reverse=True,
    )
    total = len(workspaces)
    workspaces = workspaces[bounded_offset : bounded_offset + bounded_limit]
    active_workspace_id = (
        default_workspace_id
        if any(item.get("workspaceId") == default_workspace_id for item in workspaces)
        else str((workspaces[0] if workspaces else {}).get("workspaceId") or "") or None
    )
    return {
        "ok": True,
        "type": "workspaces",
        "content": "ok",
        "workspaces": workspaces,
        "count": len(workspaces),
        "total": total,
        "offset": bounded_offset,
        "limit": bounded_limit,
        "hasMore": bounded_offset + len(workspaces) < total,
        "nextOffset": (
            bounded_offset + len(workspaces)
            if bounded_offset + len(workspaces) < total
            else None
        ),
        "workspaceId": active_workspace_id,
    }


def delete_workspace_v2(
    *,
    actor_user_id: str,
    workspace_id: str,
    confirmation_name: str,
) -> dict[str, Any]:
    from app.services.collaboration_service_v2 import (
        CollaborationError,
        require_workspace_role_v2,
    )
    from app.services.collaboration_store_v2 import get_collaboration_store_v2
    from app.services.table_resource_cleanup_v2 import cleanup_table_resources_v2
    from app.services.table_store_provider_v2 import get_table_store_v2

    workspace = get_workspace_store_v2().get_workspace(workspace_id)
    if workspace is None:
        raise CollaborationError(
            "Workspace does not exist.",
            error_type="not_found",
            status_code=404,
        )
    require_workspace_role_v2(workspace_id, actor_user_id, {"owner"})
    expected_name = str(workspace.get("name") or workspace_id).strip()
    if confirmation_name.strip() != expected_name:
        raise CollaborationError(
            "Workspace name confirmation does not match.",
            error_type="confirmation_mismatch",
            status_code=422,
        )

    table_store = get_table_store_v2()
    collaboration_store = get_collaboration_store_v2()
    deleted_table_ids: list[str] = []
    for state in table_store.list_table_metadata(limit=500):
        source = state.get("source") if isinstance(state.get("source"), dict) else {}
        if str(source.get("workspaceId") or "") != workspace_id:
            continue
        table_id = str(state.get("tableId") or "")
        if table_id and table_store.delete_table(table_id):
            cleanup_table_resources_v2(table_id)
            collaboration_store.delete_table_lease(table_id)
            deleted_table_ids.append(table_id)

    collaboration_store.delete_workspace(workspace_id)
    if not get_workspace_store_v2().delete_workspace(workspace_id):
        raise CollaborationError(
            "Workspace could not be deleted.",
            error_type="delete_failed",
            status_code=409,
        )

    next_workspace_id = _preferred_existing_workspace_id(actor_user_id)
    if next_workspace_id is None:
        next_workspace_id = "ws_" + uuid.uuid4().hex[:12]
    next_context = ensure_workspace_context_v2(
        actor_user_id=actor_user_id,
        workspace_id=next_workspace_id,
    )
    return {
        "ok": True,
        "type": "workspace_event",
        "action": "deleted",
        "content": "workspace deleted",
        "deletedWorkspaceId": workspace_id,
        "deletedWorkspaceName": expected_name,
        "deletedTableIds": deleted_table_ids,
        "deletedTableCount": len(deleted_table_ids),
        "workspaceId": next_context["workspaceId"],
        "conversationId": next_context["conversationId"],
        "activeTableId": next_context.get("activeTableId"),
    }


def switch_conversation_table_v2(
    *,
    actor_user_id: str,
    workspace_id: str | None,
    conversation_id: str | None,
    table_id: str,
) -> dict[str, Any]:
    context = ensure_workspace_context_v2(
        actor_user_id=actor_user_id,
        workspace_id=workspace_id,
        conversation_id=conversation_id,
    )
    conversation = get_workspace_store_v2().update_active_table(
        conversation_id=context["conversationId"],
        active_table_id=table_id,
    )
    return {
        **context,
        "activeTableId": table_id,
        "conversation": conversation or context["conversation"],
    }


def new_conversation_id() -> str:
    return "conv_" + uuid.uuid4().hex[:12]
