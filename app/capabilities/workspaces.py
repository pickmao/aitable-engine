from __future__ import annotations

from app.capabilities.context import CapabilityContext
from app.services.workspace_service_v2 import (
    delete_workspace_v2,
    ensure_workspace_context_v2,
    list_workspaces_v2,
    switch_conversation_table_v2,
)


class WorkspaceCapabilities:
    """Protocol-independent workspace and conversation operations."""

    def __init__(self, context: CapabilityContext):
        self.context = context

    def resolve(
        self,
        *,
        workspace_id: str | None = None,
        conversation_id: str | None = None,
        active_table_id: str | None = None,
    ):
        return ensure_workspace_context_v2(
            actor_user_id=self.context.actor_user_id,
            workspace_id=workspace_id or self.context.workspace_id,
            conversation_id=conversation_id or self.context.conversation_id,
            active_table_id=active_table_id,
        )

    def list_workspaces(self, *, limit: int = 50, offset: int = 0):
        return list_workspaces_v2(
            actor_user_id=self.context.actor_user_id,
            limit=limit,
            offset=offset,
        )

    def delete_workspace(self, workspace_id: str, *, confirmation_name: str):
        return delete_workspace_v2(
            actor_user_id=self.context.actor_user_id,
            workspace_id=workspace_id,
            confirmation_name=confirmation_name,
        )

    def switch_table(
        self,
        table_id: str,
        *,
        workspace_id: str | None = None,
        conversation_id: str | None = None,
    ):
        return switch_conversation_table_v2(
            actor_user_id=self.context.actor_user_id,
            workspace_id=workspace_id or self.context.workspace_id,
            conversation_id=conversation_id or self.context.conversation_id,
            table_id=table_id,
        )
