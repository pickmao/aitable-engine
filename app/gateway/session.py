from __future__ import annotations

from collections.abc import Mapping
from functools import wraps
from typing import Any

from app.capabilities import (
    CapabilityContext,
    ChangeSetCapabilities,
    CollectionFormCapabilities,
    TableCapabilities,
    WorkspaceCapabilities,
    ContextPackCapabilities,
)
from app.gateway.policy import ScopePolicy


TABLE_SCOPES = {
    "list_tables": "table:read",
    "get_table": "table:read",
    "get_table_version": "table:read",
    "describe_table": "table:read",
    "query_rows": "table:read",
    "aggregate_rows": "table:read",
    "get_history": "table:read",
    "export_xlsx": "table:export",
    "get_preview_summary": "table:read",
    "get_preview_window": "table:read",
    "replay": "table:read",
    "bootstrap": "table:create",
    "switch_table": "table:read",
    "delete_table": "table:delete",
    "preview_transaction": "table:preview",
    "apply_transaction": "table:direct_write",
    "undo": "table:direct_write",
}

WORKSPACE_SCOPES = {
    "resolve": "workspace:read",
    "list_workspaces": "workspace:read",
    "switch_table": "workspace:write",
    "delete_workspace": "workspace:delete",
}

CHANGE_SET_SCOPES = {
    "create": "change_set:write",
    "create_undo": "change_set:write",
    "create_redo": "change_set:write",
    "list": "change_set:read",
    "get": "change_set:read",
    "cancel": "change_set:write",
    "review": "change_set:review",
    "commit": "change_set:commit",
}

CHANGE_SET_CONDITIONAL_SCOPES = {
    "create_redo": ("approval_mode", frozenset({"auto_safe", "agent_auto"}), "change_set:commit"),
    "create": (
        "approval_mode",
        frozenset({"auto_safe", "agent_auto"}),
        "change_set:commit",
    ),
    "create_undo": (
        "approval_mode",
        frozenset({"auto_safe", "agent_auto"}),
        "change_set:commit",
    ),
}

COLLECTION_FORM_SCOPES = {
    "create_draft": "form:draft",
    "list_for_table": "form:read",
    "get": "form:read",
    "update_draft": "form:draft",
    "publish": "form:publish",
    "close": "form:publish",
}

CONTEXT_PACK_SCOPES = {
    "build": "context_pack:create",
}


class _SecuredCapabilities:
    def __init__(
        self,
        target: Any,
        context: CapabilityContext,
        policy: ScopePolicy,
        scopes: Mapping[str, str],
        conditional_scopes: Mapping[str, tuple[str, frozenset[str], str]] | None = None,
    ):
        self._target = target
        self._context = context
        self._policy = policy
        self._scopes = scopes
        self._conditional_scopes = conditional_scopes or {}

    def __getattr__(self, name: str):
        attribute = getattr(self._target, name)
        required_scope = self._scopes.get(name)
        if required_scope is None or not callable(attribute):
            return attribute

        @wraps(attribute)
        def secured(*args, **kwargs):
            self._policy.authorize(self._context, required_scope)
            conditional_scope = self._conditional_scopes.get(name)
            if conditional_scope is not None:
                argument_name, guarded_values, extra_scope = conditional_scope
                if kwargs.get(argument_name) in guarded_values:
                    self._policy.authorize(self._context, extra_scope)
            return attribute(*args, **kwargs)

        return secured


class CapabilityGateway:
    """Per-request policy session exposing secured application capabilities."""

    def __init__(self, context: CapabilityContext, *, scope_policy: ScopePolicy | None = None):
        policy = scope_policy or ScopePolicy()
        self.context = context
        self.tables = _SecuredCapabilities(
            TableCapabilities(context), context, policy, TABLE_SCOPES,
        )
        self.workspaces = _SecuredCapabilities(
            WorkspaceCapabilities(context), context, policy, WORKSPACE_SCOPES,
        )
        self.change_sets = _SecuredCapabilities(
            ChangeSetCapabilities(context),
            context,
            policy,
            CHANGE_SET_SCOPES,
            CHANGE_SET_CONDITIONAL_SCOPES,
        )
        self.context_packs = _SecuredCapabilities(
            ContextPackCapabilities(context), context, policy, CONTEXT_PACK_SCOPES,
        )
        self.collection_forms = _SecuredCapabilities(
            CollectionFormCapabilities(context), context, policy, COLLECTION_FORM_SCOPES,
        )
