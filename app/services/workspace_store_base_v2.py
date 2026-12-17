from __future__ import annotations

from typing import Any


class WorkspaceRegistryStoreV2:
    def ensure_workspace(
        self,
        *,
        workspace_id: str,
        owner_user_id: str,
        name: str,
    ) -> dict[str, Any]:
        raise NotImplementedError

    def get_workspace(self, workspace_id: str) -> dict[str, Any] | None:
        raise NotImplementedError

    def list_workspaces(
        self,
        *,
        owner_user_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        raise NotImplementedError

    def delete_workspace(self, workspace_id: str) -> bool:
        raise NotImplementedError

    def ensure_conversation(
        self,
        *,
        conversation_id: str,
        workspace_id: str,
        owner_user_id: str,
        title: str = "",
        active_table_id: str | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        raise NotImplementedError

    def update_active_table(
        self,
        *,
        conversation_id: str,
        active_table_id: str,
    ) -> dict[str, Any] | None:
        raise NotImplementedError

    def clear_active_table(self, table_id: str) -> int:
        raise NotImplementedError
