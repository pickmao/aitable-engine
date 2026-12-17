from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from app.services.workspace_store_base_v2 import WorkspaceRegistryStoreV2


class SqliteWorkspaceRegistryStoreV2(WorkspaceRegistryStoreV2):
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS workspaces (
                    workspace_id TEXT PRIMARY KEY,
                    owner_user_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS conversations (
                    conversation_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    owner_user_id TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT '',
                    active_table_id TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id)
                );

                CREATE INDEX IF NOT EXISTS idx_conversations_workspace
                ON conversations(workspace_id);
                """
            )

    @staticmethod
    def _workspace_from_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "workspaceId": row["workspace_id"],
            "ownerUserId": row["owner_user_id"],
            "name": row["name"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    @staticmethod
    def _conversation_from_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "conversationId": row["conversation_id"],
            "workspaceId": row["workspace_id"],
            "ownerUserId": row["owner_user_id"],
            "title": row["title"],
            "activeTableId": row["active_table_id"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def ensure_workspace(
        self,
        *,
        workspace_id: str,
        owner_user_id: str,
        name: str,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO workspaces (workspace_id, owner_user_id, name)
                VALUES (?, ?, ?)
                ON CONFLICT(workspace_id) DO UPDATE SET
                    updated_at = updated_at
                """,
                (workspace_id, owner_user_id, name),
            )
            row = conn.execute(
                "SELECT * FROM workspaces WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchone()
        return self._workspace_from_row(row)

    def get_workspace(self, workspace_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM workspaces WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchone()
        return self._workspace_from_row(row) if row is not None else None

    def list_workspaces(
        self,
        *,
        owner_user_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        bounded_limit = max(1, min(int(limit), 100))
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM workspaces
                WHERE owner_user_id = ?
                ORDER BY updated_at DESC, workspace_id ASC
                LIMIT ? OFFSET ?
                """,
                (owner_user_id, bounded_limit, max(0, offset)),
            ).fetchall()
        return [self._workspace_from_row(row) for row in rows]

    def delete_workspace(self, workspace_id: str) -> bool:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            exists = conn.execute(
                "SELECT 1 FROM workspaces WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchone()
            if exists is None:
                return False
            conn.execute("DELETE FROM conversations WHERE workspace_id = ?", (workspace_id,))
            conn.execute("DELETE FROM workspaces WHERE workspace_id = ?", (workspace_id,))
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
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO conversations (
                    conversation_id,
                    workspace_id,
                    owner_user_id,
                    title,
                    active_table_id
                )
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(conversation_id) DO UPDATE SET
                    active_table_id = COALESCE(conversations.active_table_id, excluded.active_table_id),
                    updated_at = updated_at
                """,
                (conversation_id, workspace_id, owner_user_id, title, active_table_id),
            )
            row = conn.execute(
                "SELECT * FROM conversations WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
        return self._conversation_from_row(row)

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
        return self._conversation_from_row(row) if row is not None else None

    def update_active_table(
        self,
        *,
        conversation_id: str,
        active_table_id: str,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE conversations
                SET active_table_id = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE conversation_id = ?
                """,
                (active_table_id, conversation_id),
            )
            row = conn.execute(
                "SELECT * FROM conversations WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
        return self._conversation_from_row(row) if row is not None else None

    def clear_active_table(self, table_id: str) -> int:
        with self._connect() as conn:
            result = conn.execute(
                """
                UPDATE conversations
                SET active_table_id = NULL,
                    updated_at = CURRENT_TIMESTAMP
                WHERE active_table_id = ?
                """,
                (table_id,),
            )
        return int(result.rowcount)
