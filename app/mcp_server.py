"""Private/team MCP adapter for the AITable capability gateway.

This process deliberately uses one fixed actor identity from the environment.
It is intended for private networks and non-production validation. Put an auth
proxy or a standards-compliant OAuth layer in front of it before public use.
"""

from __future__ import annotations

import base64
from contextvars import ContextVar
import hashlib
import os
from collections.abc import Callable
from typing import Any, Literal
import uuid
from urllib.parse import urlencode

from fastapi.encoders import jsonable_encoder
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.agent_tools.table_registry_adapter import (
    SUMMARY_TABLE_COLUMNS,
    _build_table_document,
)
from app.capabilities import CapabilityContext
from app.capabilities.results import TableCommandResultV2
from app.gateway import CapabilityGateway
from app.headless import (
    DEFAULT_SAFE_SCOPES,
    MCP_PROFILE_PRIVATE_OPERATOR,
    MCP_PROFILE_SAFE,
    all_tool_names,
    build_tool_envelope,
    visible_tool_names,
)
from app.headless.tool_catalog import scope_matches
from app.mcp_ui import TABLE_WIDGET_HTML
from app.services.context_pack_service_v2 import ContextPackError


MCP_SERVER_NAME = "aitable"
MCP_SERVER_VERSION = "0.6.0"
DEFAULT_ACTOR_USER_ID = "aitable-mcp-dev"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8010
DEFAULT_PATH = "/mcp"
TABLE_UI_RESOURCE_URI = "ui://aitable/table/v1.html"
MCP_APP_MIME_TYPE = "text/html;profile=mcp-app"
MAX_RENDER_ROWS = 50
MAX_RENDER_COLUMNS = 20
_ACTIVE_REQUEST_ID: ContextVar[str | None] = ContextVar(
    "aitable_mcp_request_id",
    default=None,
)

READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)
WRITE = ToolAnnotations(
    readOnlyHint=False,
    destructiveHint=False,
    idempotentHint=False,
    openWorldHint=False,
)
DESTRUCTIVE = ToolAnnotations(
    readOnlyHint=False,
    destructiveHint=True,
    idempotentHint=False,
    openWorldHint=False,
)


def _env_bool(name: str, *, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _actor_user_id() -> str:
    return (
        os.getenv("AITABLE_MCP_ACTOR_USER_ID")
        or os.getenv("AITABLE_SINGLE_USER_ID")
        or DEFAULT_ACTOR_USER_ID
    ).strip()


def _profile() -> str:
    raw = (os.getenv("AITABLE_MCP_PROFILE") or MCP_PROFILE_SAFE).strip().lower().replace("-", "_")
    aliases = {
        "operator": MCP_PROFILE_PRIVATE_OPERATOR,
        "private": MCP_PROFILE_PRIVATE_OPERATOR,
        "private_team": MCP_PROFILE_PRIVATE_OPERATOR,
    }
    profile = aliases.get(raw, raw)
    if profile not in {MCP_PROFILE_SAFE, MCP_PROFILE_PRIVATE_OPERATOR}:
        raise ValueError(f"unsupported AITABLE_MCP_PROFILE: {raw}")
    return profile


def _scopes() -> frozenset[str]:
    raw = (os.getenv("AITABLE_MCP_SCOPES") or "").replace(",", " ")
    configured = frozenset(part for part in raw.split() if part)
    if configured:
        return configured
    if _profile() == MCP_PROFILE_SAFE:
        return DEFAULT_SAFE_SCOPES
    return frozenset()


def _validate_runtime_configuration() -> None:
    if _profile() != MCP_PROFILE_PRIVATE_OPERATOR or _scopes():
        return
    if _env_bool("AITABLE_MCP_ALLOW_LEGACY_UNSCOPED", default=False):
        return
    raise RuntimeError(
        "private_operator requires explicit AITABLE_MCP_SCOPES; "
        "use '*' only for an intentional private development process"
    )


def _capability_context() -> CapabilityContext:
    try:
        context_epoch = int(os.getenv("AITABLE_MCP_CONTEXT_EPOCH") or 0)
    except ValueError as exc:
        raise ValueError("AITABLE_MCP_CONTEXT_EPOCH must be an integer") from exc
    return CapabilityContext(
        actor_user_id=_actor_user_id(),
        actor_type=(
            (os.getenv("AITABLE_MCP_ACTOR_TYPE") or "").strip()
            or ("operator" if _profile() == MCP_PROFILE_PRIVATE_OPERATOR else "service")
        ),
        tenant_id=(os.getenv("AITABLE_MCP_TENANT_ID") or "").strip() or None,
        workspace_id=(os.getenv("AITABLE_MCP_WORKSPACE_ID") or "").strip() or None,
        conversation_id=(os.getenv("AITABLE_MCP_CONVERSATION_ID") or "").strip() or None,
        scopes=_scopes(),
        delegated_by_user_id=(os.getenv("AITABLE_MCP_DELEGATED_BY_USER_ID") or "").strip() or None,
        request_id=_ACTIVE_REQUEST_ID.get(),
        session_id=(os.getenv("AITABLE_MCP_SESSION_ID") or "").strip() or None,
        expires_at=(os.getenv("AITABLE_MCP_EXPIRES_AT") or "").strip() or None,
        data_egress_policy=(os.getenv("AITABLE_MCP_DATA_EGRESS_POLICY") or "").strip() or None,
        context_epoch=context_epoch,
    )


def _gateway() -> CapabilityGateway:
    return CapabilityGateway(_capability_context())


def _error_payload(exc: Exception) -> dict[str, Any]:
    detail = getattr(exc, "details", None)
    if not isinstance(detail, dict):
        detail = getattr(exc, "detail", None)
    error: dict[str, Any] = {
        "type": getattr(exc, "error_type", None)
        or getattr(exc, "code", None)
        or exc.__class__.__name__,
        "message": str(exc),
        "retryable": bool(getattr(exc, "retryable", False))
        or str(getattr(exc, "error_type", ""))
        in {"conflict", "rate_limited", "stale_context", "stale_cursor", "timeout"},
    }
    status_code = getattr(exc, "status_code", None)
    if isinstance(status_code, int):
        error.setdefault("details", {})["statusCode"] = status_code
    if isinstance(detail, dict) and detail:
        error.setdefault("details", {}).update(jsonable_encoder(detail))
    return error


def _invoke(tool_name: str, action: Callable[[], Any]) -> dict[str, Any]:
    request_id = "mcp_" + uuid.uuid4().hex
    trace_id = request_id
    token = _ACTIVE_REQUEST_ID.set(request_id)
    context = _capability_context()
    try:
        value = action()
        return build_tool_envelope(
            tool_name=tool_name,
            request_id=request_id,
            trace_id=trace_id,
            context=context,
            value=value,
        )
    except Exception as exc:  # MCP needs model-readable domain errors.
        return build_tool_envelope(
            tool_name=tool_name,
            request_id=request_id,
            trace_id=trace_id,
            context=context,
            error=_error_payload(exc),
        )
    finally:
        _ACTIVE_REQUEST_ID.reset(token)


def _request_meta(meta: dict[str, Any] | None) -> dict[str, Any]:
    context = _capability_context()
    return {
        **(meta or {}),
        "requestId": _ACTIVE_REQUEST_ID.get(),
        "source": "mcp",
        "actorType": context.actor_type,
        "actorUserId": context.actor_user_id,
        "workspaceId": context.workspace_id,
        "conversationId": context.conversation_id,
    }


def _idempotent_id(prefix: str, idempotency_key: str | None, *, workspace_id: str | None = None) -> str | None:
    key = str(idempotency_key or "").strip()
    if not key:
        return None
    if len(key) > 160:
        raise ValueError("idempotency_key must not exceed 160 characters")
    identity = _capability_context()
    payload = "|".join(
        [identity.actor_user_id, (workspace_id or identity.workspace_id or "").strip(), prefix, key]
    )
    return f"{prefix}_{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:24]}"


def _context_pack_id_for_write(context_pack_id: str | None) -> str | None:
    normalized = str(context_pack_id or "").strip() or None
    if normalized is None and _profile() == MCP_PROFILE_SAFE:
        raise ContextPackError(
            "context_pack_required",
            "Safe Agent writes require context_pack_id from build_context_pack.",
        )
    return normalized


mcp = MCPServer(
    name=MCP_SERVER_NAME,
    title="AITable",
    description=(
        "Headless-first access to AITable workspaces, tables, ChangeSets, and forms, "
        "with an optional read-only MCP Apps table view."
    ),
    instructions=(
        "Use data tools before render_table. Start with list/describe/query, then "
        "build a Context Pack before creating a manual ChangeSet. Never treat UI availability as authorization. "
        "The standard safe profile cannot approve, commit, directly apply, undo, or delete. "
        "Operator-only tools are available only in an explicitly scoped private_operator process."
    ),
    version=MCP_SERVER_VERSION,
)


@mcp.resource(
    TABLE_UI_RESOURCE_URI,
    name="aitable-table-view",
    title="AITable table view",
    description="A bounded, read-only table grid rendered by an AITable MCP tool.",
    mime_type=MCP_APP_MIME_TYPE,
    meta={"ui": {"prefersBorder": True}},
)
def table_ui_resource() -> str:
    return TABLE_WIDGET_HTML


@mcp.tool(
    title="Get MCP runtime",
    description="Inspect the fixed internal identity, safe/operator profile, scopes, and tool catalog.",
    annotations=READ_ONLY,
)
def get_mcp_runtime() -> dict[str, Any]:
    def runtime() -> dict[str, Any]:
        context = _capability_context()
        return {
            "server": MCP_SERVER_NAME,
            "version": MCP_SERVER_VERSION,
            "profile": _profile(),
            "actorUserId": context.actor_user_id,
            "actorType": context.actor_type,
            "tenantId": context.tenant_id,
            "workspaceId": context.workspace_id,
            "conversationId": context.conversation_id,
            "contextEpoch": context.context_epoch,
            "scopes": sorted(context.scopes),
            "visibleTools": sorted(VISIBLE_TOOL_NAMES),
            "authentication": "fixed-internal-identity",
        }

    return _invoke("get_mcp_runtime", runtime)


# Workspace tools


@mcp.tool(
    title="Resolve workspace context",
    description="Resolve or create the current workspace/conversation context and optional active table.",
    annotations=WRITE,
)
def resolve_workspace_context(
    workspace_id: str | None = None,
    conversation_id: str | None = None,
    active_table_id: str | None = None,
) -> dict[str, Any]:
    return _invoke(
        "resolve_workspace_context",
        lambda: _gateway().workspaces.resolve(
            workspace_id=workspace_id,
            conversation_id=conversation_id,
            active_table_id=active_table_id,
        )
    )


@mcp.tool(
    title="List workspaces",
    description="List workspaces visible to the configured internal actor.",
    annotations=READ_ONLY,
)
def list_workspaces(limit: int = 50, offset: int = 0) -> dict[str, Any]:
    return _invoke(
        "list_workspaces",
        lambda: _gateway().workspaces.list_workspaces(limit=limit, offset=offset),
    )


@mcp.tool(
    title="Delete workspace",
    description="Delete a workspace. confirmation_name must exactly match its visible name.",
    annotations=DESTRUCTIVE,
)
def delete_workspace(workspace_id: str, confirmation_name: str) -> dict[str, Any]:
    return _invoke(
        "delete_workspace",
        lambda: _gateway().workspaces.delete_workspace(
            workspace_id,
            confirmation_name=confirmation_name,
        )
    )


@mcp.tool(
    title="Switch workspace table",
    description="Set the active table for a workspace/conversation context.",
    annotations=WRITE,
)
def switch_workspace_table(
    table_id: str,
    workspace_id: str | None = None,
    conversation_id: str | None = None,
) -> dict[str, Any]:
    return _invoke(
        "switch_workspace_table",
        lambda: _gateway().workspaces.switch_table(
            table_id,
            workspace_id=workspace_id,
            conversation_id=conversation_id,
        )
    )


# Table tools


@mcp.tool(
    title="List tables",
    description="List or search tables visible to the configured actor.",
    annotations=READ_ONLY,
)
def list_tables(
    query: str | None = None,
    limit: int = 20,
    offset: int = 0,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    return _invoke(
        "list_tables",
        lambda: _gateway().tables.list_tables(
            query=query,
            limit=limit,
            offset=offset,
            workspace_id=workspace_id,
        )
    )


@mcp.tool(
    title="Create table",
    description=(
        "Create a normal editable table from a name, column definitions, and optional rows. "
        "Columns use key/title/type; rows may be cell maps or objects containing cells."
    ),
    annotations=WRITE,
)
def create_table(
    name: str,
    description: str | None = None,
    columns: list[dict[str, Any]] | None = None,
    rows: list[dict[str, Any]] | None = None,
    idempotency_key: str | None = None,
    workspace_id: str | None = None,
    access_control: dict[str, Any] | None = None,
) -> dict[str, Any]:
    table = _build_table_document(
        name=name,
        description=description,
        columns=columns or SUMMARY_TABLE_COLUMNS,
        rows=rows or [],
    )
    return _invoke(
        "create_table",
        lambda: _gateway().tables.bootstrap(
            table=table,
            table_id=_idempotent_id("tbl_mcp", idempotency_key, workspace_id=workspace_id),
            workspace_id=workspace_id,
            access_control=access_control,
            overwrite=False,
            source_metadata=_request_meta(
                {
                    "source": "mcp",
                    "tool": "create_table",
                    "idempotencyKey": idempotency_key,
                }
            ),
        )
    )


@mcp.tool(
    title="Bootstrap table",
    description="Create a table from a complete TableSpec document or clone a source table ID.",
    annotations=WRITE,
)
def bootstrap_table(
    table: dict[str, Any] | None = None,
    source_table_id: str | None = None,
    table_id: str | None = None,
    access_control: dict[str, Any] | None = None,
    workspace_id: str | None = None,
    source_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return _invoke(
        "bootstrap_table",
        lambda: _gateway().tables.bootstrap(
            table=table,
            source_table_id=source_table_id,
            table_id=table_id,
            access_control=access_control,
            workspace_id=workspace_id,
            source_metadata=source_metadata,
        )
    )


@mcp.tool(
    title="Switch table",
    description="Switch the active table in the configured or supplied workspace/conversation.",
    annotations=WRITE,
)
def switch_table(
    table_id: str,
    workspace_id: str | None = None,
    conversation_id: str | None = None,
) -> dict[str, Any]:
    return _invoke(
        "switch_table",
        lambda: _gateway().tables.switch_table(
            table_id,
            workspace_id=workspace_id,
            conversation_id=conversation_id,
        )
    )


@mcp.tool(
    title="Delete table",
    description="Delete a table. confirmation_name must exactly match its visible name.",
    annotations=DESTRUCTIVE,
)
def delete_table(
    table_id: str,
    confirmation_name: str,
    workspace_id: str | None = None,
    conversation_id: str | None = None,
) -> dict[str, Any]:
    return _invoke(
        "delete_table",
        lambda: _gateway().tables.delete_table(
            table_id,
            confirmation_name=confirmation_name,
            workspace_id=workspace_id,
            conversation_id=conversation_id,
        )
    )


@mcp.tool(title="Get table", description="Read the complete current table document.", annotations=READ_ONLY)
def get_table(table_id: str) -> dict[str, Any]:
    return _invoke("get_table", lambda: _gateway().tables.get_table(table_id))


@mcp.tool(
    title="Describe table",
    description=(
        "Read table identity, schema, version, counts, and effective capabilities without rows. "
        "Use this before query_table_rows or creating a ChangeSet."
    ),
    annotations=READ_ONLY,
)
def describe_table(table_id: str) -> dict[str, Any]:
    return _invoke("describe_table", lambda: _gateway().tables.describe_table(table_id))


@mcp.tool(
    title="Query table rows",
    description=(
        'Read a version-bound row page. An equality filter is {"column":"status",'
        '"operator":"eq","value":"Open"}. Columns use schema keys.'
    ),
    annotations=READ_ONLY,
)
def query_table_rows(
    table_id: str,
    columns: list[str],
    filter: dict[str, Any] | None = None,
    order_by: list[dict[str, Any]] | None = None,
    page_size: int = 50,
    cursor: str | None = None,
    snapshot_version: int | None = None,
) -> dict[str, Any]:
    return _invoke(
        "query_table_rows",
        lambda: _gateway().tables.query_rows(
            table_id,
            columns=columns,
            filter_spec=filter,
            order_by=order_by,
            page_size=page_size,
            cursor=cursor,
            snapshot_version=snapshot_version,
        ),
    )


@mcp.tool(
    title="Aggregate table rows",
    description=(
        "Compute bounded count, distinct-count, sum, average, min, and max aggregates, "
        "optionally filtered and grouped, without returning source rows."
    ),
    annotations=READ_ONLY,
)
def aggregate_table_rows(
    table_id: str,
    aggregates: list[dict[str, Any]],
    group_by: list[str] | None = None,
    filter: dict[str, Any] | None = None,
    snapshot_version: int | None = None,
) -> dict[str, Any]:
    return _invoke(
        "aggregate_table_rows",
        lambda: _gateway().tables.aggregate_rows(
            table_id,
            aggregates=aggregates,
            group_by=group_by,
            filter_spec=filter,
            snapshot_version=snapshot_version,
        ),
    )


@mcp.tool(
    title="Get table version",
    description="Read the current version number for conflict-aware writes.",
    annotations=READ_ONLY,
)
def get_table_version(table_id: str) -> dict[str, Any]:
    return _invoke(
        "get_table_version",
        lambda: _gateway().tables.get_table_version(table_id),
    )


@mcp.tool(
    title="Get table history",
    description="Read committed transaction history for a table.",
    annotations=READ_ONLY,
)
def get_table_history(table_id: str) -> dict[str, Any]:
    return _invoke(
        "get_table_history",
        lambda: _gateway().tables.get_history(table_id),
    )


@mcp.tool(
    title="Replay table",
    description="Replay table history and return the reconstructed state.",
    annotations=READ_ONLY,
)
def replay_table(table_id: str) -> dict[str, Any]:
    return _invoke("replay_table", lambda: _gateway().tables.replay(table_id))


@mcp.tool(
    title="Get table summary",
    description="Read row/column counts, version, and compact preview metadata.",
    annotations=READ_ONLY,
)
def get_table_summary(table_id: str) -> dict[str, Any]:
    return _invoke(
        "get_table_summary",
        lambda: _gateway().tables.get_preview_summary(table_id),
    )


@mcp.tool(
    title="Get table window",
    description="Read a bounded window of table cells before planning or applying a change.",
    annotations=READ_ONLY,
)
def get_table_window(
    table_id: str,
    start_row: int = 0,
    end_row: int = 19,
    start_col: int = 0,
    end_col: int = 7,
    include_raw: bool = False,
    include_style: bool = False,
) -> dict[str, Any]:
    def read_window() -> Any:
        if min(start_row, end_row, start_col, end_col) < 0:
            error = ValueError("table window indices must be non-negative")
            error.error_type = "invalid_tool_input"  # type: ignore[attr-defined]
            error.status_code = 422  # type: ignore[attr-defined]
            raise error
        if end_row < start_row or end_col < start_col:
            error = ValueError("table window end indices must not precede start indices")
            error.error_type = "invalid_tool_input"  # type: ignore[attr-defined]
            error.status_code = 422  # type: ignore[attr-defined]
            raise error
        return _gateway().tables.get_preview_window(
            table_id,
            start_row=start_row,
            end_row=end_row,
            start_col=start_col,
            end_col=end_col,
            include_raw=include_raw,
            include_style=include_style,
        )

    return _invoke(
        "get_table_window",
        read_window,
    )


@mcp.tool(
    title="Open native table view",
    description="Return the editable AITable URL, optionally opening a specific ChangeSet for human review.",
    annotations=READ_ONLY,
)
def open_table_view(
    table_id: str,
    workspace_id: str | None = None,
    conversation_id: str | None = None,
    change_set_id: str | None = None,
) -> dict[str, Any]:
    def build_view() -> Any:
        version_result = _gateway().tables.get_table_version(table_id)
        if not version_result.ok:
            return version_result
        context = _capability_context()
        params = {"tableId": table_id, "source": "mcp"}
        resolved_workspace = version_result.workspace_id or workspace_id or context.workspace_id
        resolved_conversation = conversation_id or version_result.conversation_id or context.conversation_id
        if resolved_workspace:
            params["workspaceId"] = resolved_workspace
        if resolved_conversation:
            params["conversationId"] = resolved_conversation
        if change_set_id:
            if not scope_matches(context.scopes, "change_set:read"):
                return TableCommandResultV2(
                    ok=False, type="error", content="Review links require change_set:read.",
                    error={"type": "permission_denied", "statusCode": 403},
                )
            proposal = _gateway().change_sets.get(change_set_id)
            if not proposal.ok:
                return proposal
            if proposal.table_id != table_id:
                return TableCommandResultV2(
                    ok=False, type="error", content="ChangeSet does not belong to this table.",
                    error={"type": "not_found", "statusCode": 404},
                )
            params["changeSetId"] = change_set_id
        base_url = (os.getenv("AITABLE_NATIVE_APP_URL") or "http://127.0.0.1:5174").strip().rstrip("/")
        return {
            "surface": "native",
            "openMode": "focus_or_new_tab",
            "nativeViewUrl": f"{base_url}/?{urlencode(params)}",
            "tableId": table_id,
            "workspaceId": resolved_workspace,
            "conversationId": resolved_conversation,
            "currentVersion": version_result.current_version,
        }

    return _invoke("open_table_view", build_view)


@mcp.tool(
    title="Render table",
    description=(
        "Render one already identified AITable table as a bounded read-only grid. "
        "Call describe_table or get_table_window first so the table and range are known."
    ),
    annotations=READ_ONLY,
    meta={
        "ui": {"resourceUri": TABLE_UI_RESOURCE_URI},
        "openai/outputTemplate": TABLE_UI_RESOURCE_URI,
        "openai/toolInvocation/invoking": "正在加载表格…",
        "openai/toolInvocation/invoked": "表格已显示",
    },
)
def render_table(
    table_id: str,
    start_row: int = 0,
    end_row: int = 19,
    start_col: int = 0,
    end_col: int = 7,
) -> dict[str, Any]:
    def render() -> Any:
        if min(start_row, end_row, start_col, end_col) < 0:
            error = ValueError("table render indices must be non-negative")
            error.error_type = "invalid_tool_input"  # type: ignore[attr-defined]
            error.status_code = 422  # type: ignore[attr-defined]
            raise error
        if end_row < start_row or end_col < start_col:
            error = ValueError("table render end indices must not precede start indices")
            error.error_type = "invalid_tool_input"  # type: ignore[attr-defined]
            error.status_code = 422  # type: ignore[attr-defined]
            raise error
        row_count = end_row - start_row + 1
        column_count = end_col - start_col + 1
        if row_count > MAX_RENDER_ROWS or column_count > MAX_RENDER_COLUMNS:
            error = ValueError(
                f"table render is limited to {MAX_RENDER_ROWS} rows and "
                f"{MAX_RENDER_COLUMNS} columns"
            )
            error.error_type = "render_budget_exceeded"  # type: ignore[attr-defined]
            error.status_code = 422  # type: ignore[attr-defined]
            raise error

        gateway = _gateway()
        summary_result = gateway.tables.get_preview_summary(table_id)
        if not summary_result.ok:
            return summary_result
        window_result = gateway.tables.get_preview_window(
            table_id,
            start_row=start_row,
            end_row=end_row,
            start_col=start_col,
            end_col=end_col,
            include_raw=False,
            include_style=False,
        )
        if not window_result.ok:
            return window_result

        summary = summary_result.preview or {}
        window = window_result.preview or {}
        readonly_columns = [
            {**column, "readonly": True}
            for column in window.get("columns") or []
            if isinstance(column, dict)
        ]
        readonly_rows = []
        for row in window.get("rows") or []:
            if not isinstance(row, dict):
                continue
            readonly_rows.append(
                {
                    **row,
                    "cells": [
                        {**cell, "readonly": True}
                        for cell in row.get("cells") or []
                        if isinstance(cell, dict)
                    ],
                }
            )
        return {
            "surface": "inline",
            "readOnly": True,
            "tableId": table_id,
            "name": summary.get("name") or table_id,
            "description": summary.get("description") or "",
            "version": window.get("version") or summary.get("version"),
            "rowCount": summary.get("rowCount"),
            "columnCount": summary.get("columnCount"),
            "range": window.get("range"),
            "window": window.get("window") or {},
            "columns": readonly_columns,
            "rows": readonly_rows,
        }

    return _invoke("render_table", render)


@mcp.tool(
    title="Preview table transaction",
    description=(
        "Preview operations without committing them. Supported ops include update_cell, "
        "batch_update, add_row, delete_row, move_row, resize_row, add_column, delete_column, "
        "move_column, resize_column, merge_cells, and unmerge_cells."
    ),
    annotations=WRITE,
)
def preview_table_transaction(
    table_id: str,
    ops: list[dict[str, Any]],
    tx_id: str | None = None,
    base_version: int | None = None,
    read_set: list[str] | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return _invoke(
        "preview_table_transaction",
        lambda: _gateway().tables.preview_transaction(
            table_id,
            ops=ops,
            tx_id=tx_id,
            base_version=base_version,
            read_set=read_set,
            meta=_request_meta(meta),
        )
    )


@mcp.tool(
    title="Apply table transaction",
    description="Commit table operations directly, optionally validating a prior preview ID.",
    annotations=DESTRUCTIVE,
)
def apply_table_transaction(
    table_id: str,
    ops: list[dict[str, Any]],
    tx_id: str | None = None,
    base_version: int | None = None,
    read_set: list[str] | None = None,
    meta: dict[str, Any] | None = None,
    preview_id: str | None = None,
) -> dict[str, Any]:
    return _invoke(
        "apply_table_transaction",
        lambda: _gateway().tables.apply_transaction(
            table_id,
            ops=ops,
            tx_id=tx_id,
            base_version=base_version,
            read_set=read_set,
            meta=_request_meta(meta),
            preview_id=preview_id,
        )
    )


@mcp.tool(
    title="Undo table transaction",
    description="Directly undo the latest committed table transaction.",
    annotations=DESTRUCTIVE,
)
def undo_table_transaction(table_id: str, tx_id: str | None = None) -> dict[str, Any]:
    return _invoke(
        "undo_table_transaction",
        lambda: _gateway().tables.undo(table_id, tx_id=tx_id),
    )


@mcp.tool(
    title="Export table to XLSX",
    description=(
        "Generate an XLSX export. The binary is returned as base64 only when "
        "include_content_base64 is true."
    ),
    annotations=READ_ONLY,
)
def export_table_xlsx(
    table_id: str,
    include_content_base64: bool = False,
) -> dict[str, Any]:
    def export() -> dict[str, Any]:
        artifact = _gateway().tables.export_xlsx(table_id)
        data: dict[str, Any] = {
            "filename": artifact.filename,
            "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "sourceVersion": artifact.source_version,
            "workspaceId": artifact.workspace_id,
            "rowCount": artifact.row_count,
            "columnCount": artifact.column_count,
            "sizeBytes": len(artifact.content),
        }
        if include_content_base64:
            max_bytes = int(os.getenv("AITABLE_MCP_EXPORT_MAX_BYTES") or 1048576)
            if len(artifact.content) > max_bytes:
                error = ValueError(
                    "XLSX content exceeds the synchronous MCP byte budget; "
                    "request metadata only or use an asynchronous export job"
                )
                error.error_type = "budget_exceeded"  # type: ignore[attr-defined]
                error.status_code = 413  # type: ignore[attr-defined]
                error.details = {  # type: ignore[attr-defined]
                    "sizeBytes": len(artifact.content),
                    "maxBytes": max_bytes,
                }
                raise error
            data["contentBase64"] = base64.b64encode(artifact.content).decode("ascii")
        return data

    return _invoke("export_table_xlsx", export)


# ChangeSet tools


@mcp.tool(
    title="Build Context Pack",
    description=(
        "Build a short-lived server-authored context for a proposed table write. "
        "The result binds table version, schema hash, context epoch, allowed operations, "
        "and affected-data limits. Pass its contextPackId to create_change_set."
    ),
    annotations=READ_ONLY,
)
def build_context_pack(
    table_id: str,
    allowed_ops: list[str] | None = None,
    max_affected_rows: int | None = None,
    max_affected_cells: int | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    return _invoke(
        "build_context_pack",
        lambda: _gateway().context_packs.build(
            table_id,
            allowed_ops=allowed_ops,
            max_affected_rows=max_affected_rows,
            max_affected_cells=max_affected_cells,
            idempotency_key=idempotency_key,
        ),
    )


@mcp.tool(
    title="Create change set",
    description=(
        'Create a ChangeSet for human review. A cell edit is {"op":"update_cell",'
        '"target":{"by":"id","value":"row_001"},"column_key":"status","value":"Fixed"}. '
        "Use real row IDs and schema keys. Row, column and merge operations are also supported."
    ),
    annotations=WRITE,
)
def create_change_set(
    table_id: str,
    ops: list[dict[str, Any]],
    context_pack_id: str | None = None,
    user_intent: str | None = None,
    idempotency_key: str | None = None,
    base_version: int | None = None,
    read_set: list[str] | None = None,
    preconditions: dict[str, Any] | None = None,
    meta: dict[str, Any] | None = None,
    preview_id: str | None = None,
) -> dict[str, Any]:
    return _invoke(
        "create_change_set",
        lambda: _gateway().change_sets.create(
            table_id,
            ops=ops,
            user_intent=user_intent,
            approval_mode="manual",
            change_set_id=_idempotent_id("cs_mcp", idempotency_key),
            tx_id=None,
            base_version=base_version,
            read_set=read_set,
            preconditions=preconditions,
            meta=_request_meta({**(meta or {}), "idempotencyKey": idempotency_key}),
            preview_id=preview_id,
            context_pack_id=_context_pack_id_for_write(context_pack_id),
        )
    )


@mcp.tool(
    title="Create undo change set",
    description="Create a reviewable ChangeSet that proposes undoing the latest table change.",
    annotations=WRITE,
)
def create_undo_change_set(
    table_id: str,
    context_pack_id: str | None = None,
    idempotency_key: str | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return _invoke(
        "create_undo_change_set",
        lambda: _gateway().change_sets.create_undo(
            table_id,
            approval_mode="manual",
            change_set_id=_idempotent_id("cs_undo_mcp", idempotency_key),
            tx_id=None,
            meta=_request_meta({**(meta or {}), "idempotencyKey": idempotency_key}),
            context_pack_id=_context_pack_id_for_write(context_pack_id),
        )
    )


@mcp.tool(
    title="List change sets",
    description="List recent ChangeSets for a table.",
    annotations=READ_ONLY,
)
def list_change_sets(
    table_id: str,
    limit: int = 50,
    offset: int = 0,
    status: str | None = None,
) -> dict[str, Any]:
    return _invoke(
        "list_change_sets",
        lambda: _gateway().change_sets.list(
            table_id,
            limit=limit,
            offset=offset,
            status=status,
        ),
    )


@mcp.tool(
    title="Get change set",
    description="Read one ChangeSet, including preview and approval state.",
    annotations=READ_ONLY,
)
def get_change_set(change_set_id: str) -> dict[str, Any]:
    return _invoke(
        "get_change_set",
        lambda: _gateway().change_sets.get(change_set_id),
    )


@mcp.tool(
    title="Cancel change set",
    description="Cancel a pending ChangeSet without deleting its audit record or changing table data.",
    annotations=WRITE,
)
def cancel_change_set(
    change_set_id: str,
    reason: str | None = None,
) -> dict[str, Any]:
    return _invoke(
        "cancel_change_set",
        lambda: _gateway().change_sets.cancel(change_set_id, reason=reason),
    )


@mcp.tool(
    title="Review change set",
    description="Approve or reject a ChangeSet and optionally commit immediately after approval.",
    annotations=DESTRUCTIVE,
)
def review_change_set(
    change_set_id: str,
    action: Literal["approve", "reject"],
    reason: str | None = None,
    commit_after_approval: bool = False,
) -> dict[str, Any]:
    return _invoke(
        "review_change_set",
        lambda: _gateway().change_sets.review(
            change_set_id,
            action=action,
            reviewer_id=_capability_context().actor_user_id,
            reason=reason,
            commit_after_approval=commit_after_approval,
        )
    )


@mcp.tool(
    title="Commit change set",
    description="Commit an approved ChangeSet to its table.",
    annotations=DESTRUCTIVE,
)
def commit_change_set(change_set_id: str, tx_id: str | None = None) -> dict[str, Any]:
    return _invoke(
        "commit_change_set",
        lambda: _gateway().change_sets.commit(change_set_id, tx_id=tx_id),
    )


# Collection form tools


@mcp.tool(
    title="Create collection form draft",
    description=(
        "Create a collection-form draft. Payload follows the AITable form schema with "
        "tableId, title, identityMode, repeatPolicy, identity, and fields."
    ),
    annotations=WRITE,
)
def create_collection_form_draft(payload: dict[str, Any]) -> dict[str, Any]:
    return _invoke(
        "create_collection_form_draft",
        lambda: _gateway().collection_forms.create_draft(payload),
    )


@mcp.tool(
    title="List collection forms",
    description="List collection forms attached to a table.",
    annotations=READ_ONLY,
)
def list_collection_forms(table_id: str) -> dict[str, Any]:
    return _invoke(
        "list_collection_forms",
        lambda: _gateway().collection_forms.list_for_table(table_id),
    )


@mcp.tool(
    title="Get collection form",
    description="Read a collection form draft or published form owned by the actor.",
    annotations=READ_ONLY,
)
def get_collection_form(form_id: str) -> dict[str, Any]:
    return _invoke(
        "get_collection_form",
        lambda: _gateway().collection_forms.get(form_id),
    )


@mcp.tool(
    title="Update collection form draft",
    description="Update editable collection-form draft fields.",
    annotations=WRITE,
)
def update_collection_form_draft(
    form_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    return _invoke(
        "update_collection_form_draft",
        lambda: _gateway().collection_forms.update_draft(form_id, payload),
    )


@mcp.tool(
    title="Publish collection form",
    description="Publish a collection-form draft and create or refresh its public link.",
    annotations=WRITE,
)
def publish_collection_form(form_id: str) -> dict[str, Any]:
    return _invoke(
        "publish_collection_form",
        lambda: _gateway().collection_forms.publish(form_id),
    )


@mcp.tool(
    title="Close collection form",
    description="Close a published collection form so it no longer accepts submissions.",
    annotations=DESTRUCTIVE,
)
def close_collection_form(form_id: str) -> dict[str, Any]:
    return _invoke(
        "close_collection_form",
        lambda: _gateway().collection_forms.close(form_id),
    )


def _configure_tool_catalog() -> frozenset[str]:
    visible = visible_tool_names(_profile(), _scopes())
    for tool_name in all_tool_names() - visible:
        mcp.remove_tool(tool_name)
    return visible


_validate_runtime_configuration()
VISIBLE_TOOL_NAMES = _configure_tool_catalog()


@mcp.custom_route("/healthz", methods=["GET"], include_in_schema=False)
async def healthz(_: Request) -> JSONResponse:
    return JSONResponse(
        {
            "ok": True,
            "server": MCP_SERVER_NAME,
            "version": MCP_SERVER_VERSION,
            "actorUserId": _actor_user_id(),
            "profile": _profile(),
            "toolCount": len(VISIBLE_TOOL_NAMES),
        }
    )


def _host() -> str:
    return (os.getenv("AITABLE_MCP_HOST") or DEFAULT_HOST).strip()


def _port() -> int:
    return int(os.getenv("AITABLE_MCP_PORT") or DEFAULT_PORT)


def _path() -> str:
    raw = (os.getenv("AITABLE_MCP_PATH") or DEFAULT_PATH).strip()
    return raw if raw.startswith("/") else f"/{raw}"


app = mcp.streamable_http_app(
    streamable_http_path=_path(),
    json_response=_env_bool("AITABLE_MCP_JSON_RESPONSE", default=True),
    stateless_http=_env_bool("AITABLE_MCP_STATELESS_HTTP", default=True),
    host=_host(),
)


def main() -> None:
    _validate_runtime_configuration()
    mcp.run(
        "streamable-http",
        host=_host(),
        port=_port(),
        streamable_http_path=_path(),
        json_response=_env_bool("AITABLE_MCP_JSON_RESPONSE", default=True),
        stateless_http=_env_bool("AITABLE_MCP_STATELESS_HTTP", default=True),
    )


if __name__ == "__main__":
    main()
