"""Headless tool catalog and actor-profile visibility rules."""

from __future__ import annotations

from collections.abc import Iterable


MCP_PROFILE_SAFE = "safe"
MCP_PROFILE_PRIVATE_OPERATOR = "private_operator"

DEFAULT_SAFE_SCOPES = frozenset(
    {
        "workspace:read",
        "table:read",
        "change_set:read",
        "change_set:write",
        "context_pack:create",
    }
)

# Tools that a standard Agent may see. A non-None value is also the scope
# required for the tool to appear in tools/list.
SAFE_TOOL_SCOPES: dict[str, str | None] = {
    "get_mcp_runtime": None,
    "list_workspaces": "workspace:read",
    "list_tables": "table:read",
    "describe_table": "table:read",
    "query_table_rows": "table:read",
    "aggregate_table_rows": "table:read",
    "get_table_version": "table:read",
    "get_table_summary": "table:read",
    "get_table_window": "table:read",
    "open_table_view": "table:read",
    "render_table": "table:read",
    "get_table_history": "table:read",
    "replay_table": "table:read",
    "build_context_pack": "context_pack:create",
    "create_change_set": "change_set:write",
    "create_undo_change_set": "change_set:write",
    "cancel_change_set": "change_set:write",
    "list_change_sets": "change_set:read",
    "get_change_set": "change_set:read",
    # Policy-gated resource actions become visible only when the profile has
    # the corresponding explicit scope.
    "create_table": "table:create",
    "switch_workspace_table": "workspace:write",
    "switch_table": "workspace:write",
    "export_table_xlsx": "table:export",
    "list_collection_forms": "form:read",
    "get_collection_form": "form:read",
    "create_collection_form_draft": "form:draft",
    "update_collection_form_draft": "form:draft",
}

# Operator-only tools never enter the standard model catalog, even when the
# standard profile happens to carry a broad namespace scope.
OPERATOR_ONLY_TOOL_SCOPES: dict[str, str] = {
    "resolve_workspace_context": "workspace:write",
    "delete_workspace": "workspace:delete",
    "bootstrap_table": "table:create",
    "delete_table": "table:delete",
    "get_table": "table:read",
    "preview_table_transaction": "table:preview",
    "apply_table_transaction": "table:direct_write",
    "undo_table_transaction": "table:direct_write",
    "review_change_set": "change_set:review",
    "commit_change_set": "change_set:commit",
    "publish_collection_form": "form:publish",
    "close_collection_form": "form:publish",
}


def scope_matches(scopes: Iterable[str], required_scope: str) -> bool:
    normalized = frozenset(str(scope).strip() for scope in scopes if str(scope).strip())
    if "*" in normalized or required_scope in normalized:
        return True
    namespace, _, _ = required_scope.partition(":")
    return f"{namespace}:*" in normalized


def all_tool_names() -> frozenset[str]:
    return frozenset({*SAFE_TOOL_SCOPES, *OPERATOR_ONLY_TOOL_SCOPES})


def visible_tool_names(profile: str, scopes: Iterable[str]) -> frozenset[str]:
    if profile not in {MCP_PROFILE_SAFE, MCP_PROFILE_PRIVATE_OPERATOR}:
        raise ValueError(f"unsupported MCP profile: {profile}")

    catalog = dict(SAFE_TOOL_SCOPES)
    if profile == MCP_PROFILE_PRIVATE_OPERATOR:
        catalog.update(OPERATOR_ONLY_TOOL_SCOPES)

    visible: set[str] = set()
    for tool_name, required_scope in catalog.items():
        if required_scope is None or scope_matches(scopes, required_scope):
            visible.add(tool_name)
    return frozenset(visible)
