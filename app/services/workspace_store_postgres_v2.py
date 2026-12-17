from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from typing import Any

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:  # pragma: no cover - optional dependency in some envs
    psycopg2 = None
    RealDictCursor = None

from app.services.workspace_store_base_v2 import WorkspaceRegistryStoreV2


class PostgresWorkspaceRegistryStoreV2(WorkspaceRegistryStoreV2):
    def __init__(
        self,
        *,
        dsn: str | None = None,
        connect_kwargs: dict[str, Any] | None = None,
    ):
        if psycopg2 is None:
            raise RuntimeError("psycopg2 is required for PostgresWorkspaceRegistryStoreV2")
        self.dsn = dsn
        self.connect_kwargs = deepcopy(connect_kwargs or {})
        self._init_db()

    @contextmanager
    def _connect(self):
        conn = (
            psycopg2.connect(self.dsn)
            if self.dsn
            else psycopg2.connect(**self.connect_kwargs)
        )
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS workspaces (
                        workspace_id TEXT PRIMARY KEY,
                        owner_user_id TEXT NOT NULL,
                        name TEXT NOT NULL,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS conversations (
                        conversation_id TEXT PRIMARY KEY,
                        workspace_id TEXT NOT NULL REFERENCES workspaces(workspace_id),
                        owner_user_id TEXT NOT NULL,
                        title TEXT NOT NULL DEFAULT '',
                        active_table_id TEXT,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_conversations_workspace
                    ON conversations(workspace_id)
                    """
                )

    @staticmethod
    def _workspace_from_row(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "workspaceId": row["workspace_id"],
            "ownerUserId": row["owner_user_id"],
            "name": row["name"],
            "createdAt": str(row["created_at"]),
            "updatedAt": str(row["updated_at"]),
        }

    @staticmethod
    def _conversation_from_row(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "conversationId": row["conversation_id"],
            "workspaceId": row["workspace_id"],
            "ownerUserId": row["owner_user_id"],
            "title": row["title"],
            "activeTableId": row["active_table_id"],
            "createdAt": str(row["created_at"]),
            "updatedAt": str(row["updated_at"]),
        }

    def ensure_workspace(
        self,
        *,
        workspace_id: str,
        owner_user_id: str,
        name: str,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    INSERT INTO workspaces (workspace_id, owner_user_id, name)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (workspace_id) DO UPDATE SET
                        updated_at = workspaces.updated_at
                    """,
                    (workspace_id, owner_user_id, name),
                )
                cur.execute(
                    "SELECT * FROM workspaces WHERE workspace_id = %s",
                    (workspace_id,),
                )
                row = cur.fetchone()
        return self._workspace_from_row(row)

    def get_workspace(self, workspace_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT * FROM workspaces WHERE workspace_id = %s",
                    (workspace_id,),
                )
                row = cur.fetchone()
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
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT * FROM workspaces
                    WHERE owner_user_id = %s
                    ORDER BY updated_at DESC, workspace_id ASC
                    LIMIT %s OFFSET %s
                    """,
                    (owner_user_id, bounded_limit, max(0, offset)),
                )
                rows = cur.fetchall()
        return [self._workspace_from_row(row) for row in rows]

    def delete_workspace(self, workspace_id: str) -> bool:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM conversations WHERE workspace_id = %s", (workspace_id,))
                cur.execute("DELETE FROM workspaces WHERE workspace_id = %s", (workspace_id,))
                changed = cur.rowcount
        return changed > 0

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
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    INSERT INTO conversations (
                        conversation_id,
                        workspace_id,
                        owner_user_id,
                        title,
                        active_table_id
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (conversation_id) DO UPDATE SET
                        active_table_id = COALESCE(conversations.active_table_id, EXCLUDED.active_table_id),
                        updated_at = conversations.updated_at
                    """,
                    (conversation_id, workspace_id, owner_user_id, title, active_table_id),
                )
                cur.execute(
                    "SELECT * FROM conversations WHERE conversation_id = %s",
                    (conversation_id,),
                )
                row = cur.fetchone()
        return self._conversation_from_row(row)

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT * FROM conversations WHERE conversation_id = %s",
                    (conversation_id,),
                )
                row = cur.fetchone()
        return self._conversation_from_row(row) if row is not None else None

    def update_active_table(
        self,
        *,
        conversation_id: str,
        active_table_id: str,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    UPDATE conversations
                    SET active_table_id = %s,
                        updated_at = NOW()
                    WHERE conversation_id = %s
                    """,
                    (active_table_id, conversation_id),
                )
                cur.execute(
                    "SELECT * FROM conversations WHERE conversation_id = %s",
                    (conversation_id,),
                )
                row = cur.fetchone()
        return self._conversation_from_row(row) if row is not None else None

    def clear_active_table(self, table_id: str) -> int:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE conversations
                    SET active_table_id = NULL,
                        updated_at = NOW()
                    WHERE active_table_id = %s
                    """,
                    (table_id,),
                )
                changed = cur.rowcount
        return changed
