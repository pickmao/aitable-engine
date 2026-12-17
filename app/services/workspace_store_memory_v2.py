from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.services.workspace_store_base_v2 import WorkspaceRegistryStoreV2


class InMemoryWorkspaceRegistryStoreV2(WorkspaceRegistryStoreV2):
    def __init__(self) -> None:
        self.workspaces: dict[str, dict[str, Any]] = {}
        self.conversations: dict[str, dict[str, Any]] = {}

    def ensure_workspace(
        self,
        *,
        workspace_id: str,
        owner_user_id: str,
        name: str,
    ) -> dict[str, Any]:
        current = self.workspaces.get(workspace_id)
        if current is None:
            current = {
                "workspaceId": workspace_id,
                "ownerUserId": owner_user_id,
                "name": name,
                "createdAt": "",
                "updatedAt": "",
            }
            self.workspaces[workspace_id] = current
        return deepcopy(current)

    def get_workspace(self, workspace_id: str) -> dict[str, Any] | None:
        current = self.workspaces.get(workspace_id)
        return deepcopy(current) if current is not None else None

    def list_workspaces(
        self,
        *,
        owner_user_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        items = [
            deepcopy(workspace)
            for workspace in self.workspaces.values()
            if workspace.get("ownerUserId") == owner_user_id
        ]
        items.sort(key=lambda item: (item.get("updatedAt") or "", item.get("workspaceId") or ""), reverse=True)
        return items[max(0, offset): max(0, offset) + max(1, min(int(limit), 100))]

    def delete_workspace(self, workspace_id: str) -> bool:
        if self.workspaces.pop(workspace_id, None) is None:
            return False
        self.conversations = {
            conversation_id: conversation
            for conversation_id, conversation in self.conversations.items()
            if conversation.get("workspaceId") != workspace_id
        }
        return True

    def ensure_conversation(
        self,
        *,
        conversation_id: str,
        workspace_id: str,
        owner_user_id: str,
        title: str = "",
        active_table_id: str | None = None,
    ) -> dict[str, Any]:
        current = self.conversations.get(conversation_id)
        if current is None:
            current = {
                "conversationId": conversation_id,
                "workspaceId": workspace_id,
                "ownerUserId": owner_user_id,
                "title": title,
                "activeTableId": active_table_id,
                "createdAt": "",
                "updatedAt": "",
            }
            self.conversations[conversation_id] = current
        elif active_table_id and not current.get("activeTableId"):
            current["activeTableId"] = active_table_id
        return deepcopy(current)

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        current = self.conversations.get(conversation_id)
        return deepcopy(current) if current is not None else None

    def update_active_table(
        self,
        *,
        conversation_id: str,
        active_table_id: str,
    ) -> dict[str, Any] | None:
        current = self.conversations.get(conversation_id)
        if current is None:
            return None
        current["activeTableId"] = active_table_id
        return deepcopy(current)

    def clear_active_table(self, table_id: str) -> int:
        changed = 0
        for conversation in self.conversations.values():
            if conversation.get("activeTableId") != table_id:
                continue
            conversation["activeTableId"] = None
            changed += 1
        return changed
