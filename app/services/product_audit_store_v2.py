from __future__ import annotations

import json
import os
import sqlite3
from threading import Lock
from copy import deepcopy
from pathlib import Path
from threading import RLock
from typing import Any, Protocol


DEFAULT_PRODUCT_AUDIT_DB_PATH = (
    Path(__file__).resolve().parents[2] / ".runtime" / "product_audit_v2.sqlite3"
)


class ProductAuditStoreV2(Protocol):
    def health(self) -> None: ...

    def append_event(self, event: dict[str, Any]) -> None: ...

    def list_events(
        self,
        *,
        action: str | None = None,
        actor_user_id: str | None = None,
        workspace_id: str | None = None,
        table_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]: ...


class InMemoryProductAuditStoreV2:
    def __init__(self):
        self._events: list[dict[str, Any]] = []
        self._lock = RLock()

    def health(self) -> None:
        return None

    def append_event(self, event: dict[str, Any]) -> None:
        with self._lock:
            self._events.append(deepcopy(event))

    def list_events(
        self,
        *,
        action: str | None = None,
        actor_user_id: str | None = None,
        workspace_id: str | None = None,
        table_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        bounded_limit = max(1, min(int(limit), 500))
        with self._lock:
            events = [
                event
                for event in reversed(self._events)
                if (not action or event.get("action") == action)
                and (not actor_user_id or event.get("actorUserId") == actor_user_id)
                and (not workspace_id or event.get("workspaceId") == workspace_id)
                and (not table_id or event.get("tableId") == table_id)
            ]
            return deepcopy(events[:bounded_limit])


class SqliteProductAuditStoreV2:
    def __init__(self, db_path: str | Path = DEFAULT_PRODUCT_AUDIT_DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=30)
        connection.row_factory = sqlite3.Row
        return connection

    def _init_db(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS product_audit_events_v2 (
                    event_id TEXT PRIMARY KEY,
                    action TEXT NOT NULL,
                    actor_user_id TEXT NOT NULL,
                    workspace_id TEXT,
                    table_id TEXT,
                    created_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_product_audit_action_created_v2
                    ON product_audit_events_v2(action, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_product_audit_workspace_table_v2
                    ON product_audit_events_v2(workspace_id, table_id, created_at DESC);
                """
            )

    def health(self) -> None:
        with self._connect() as connection:
            connection.execute("SELECT 1").fetchone()

    def append_event(self, event: dict[str, Any]) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO product_audit_events_v2 (
                    event_id, action, actor_user_id, workspace_id,
                    table_id, created_at, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event["eventId"],
                    event["action"],
                    event["actorUserId"],
                    event.get("workspaceId"),
                    event.get("tableId"),
                    event["createdAt"],
                    json.dumps(event, ensure_ascii=False, separators=(",", ":")),
                ),
            )

    def list_events(
        self,
        *,
        action: str | None = None,
        actor_user_id: str | None = None,
        workspace_id: str | None = None,
        table_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        for column, value in (
            ("action", action),
            ("actor_user_id", actor_user_id),
            ("workspace_id", workspace_id),
            ("table_id", table_id),
        ):
            if value:
                clauses.append(f"{column} = ?")
                params.append(value)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(int(limit), 500)))
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT payload_json
                FROM product_audit_events_v2
                {where}
                ORDER BY created_at DESC, rowid DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]


class PostgresProductAuditStoreV2:
    def __init__(
        self,
        *,
        dsn: str | None = None,
        connect_kwargs: dict[str, Any] | None = None,
    ):
        self.dsn = dsn
        self.connect_kwargs = connect_kwargs or {}
        self._init_db()

    def _connect(self):
        import psycopg2

        if self.dsn:
            return psycopg2.connect(self.dsn)
        return psycopg2.connect(**self.connect_kwargs)

    def _init_db(self) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS product_audit_events_v2 (
                        event_id TEXT PRIMARY KEY,
                        action TEXT NOT NULL,
                        actor_user_id TEXT NOT NULL,
                        workspace_id TEXT,
                        table_id TEXT,
                        created_at TIMESTAMPTZ NOT NULL,
                        payload_json JSONB NOT NULL
                    )
                    """
                )

    def health(self) -> None:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
                cursor.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_product_audit_action_created_v2
                    ON product_audit_events_v2(action, created_at DESC)
                    """
                )
                cursor.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_product_audit_workspace_table_v2
                    ON product_audit_events_v2(workspace_id, table_id, created_at DESC)
                    """
                )

    def append_event(self, event: dict[str, Any]) -> None:
        from psycopg2.extras import Json

        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO product_audit_events_v2 (
                        event_id, action, actor_user_id, workspace_id,
                        table_id, created_at, payload_json
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        event["eventId"],
                        event["action"],
                        event["actorUserId"],
                        event.get("workspaceId"),
                        event.get("tableId"),
                        event["createdAt"],
                        Json(event),
                    ),
                )

    def list_events(
        self,
        *,
        action: str | None = None,
        actor_user_id: str | None = None,
        workspace_id: str | None = None,
        table_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        for column, value in (
            ("action", action),
            ("actor_user_id", actor_user_id),
            ("workspace_id", workspace_id),
            ("table_id", table_id),
        ):
            if value:
                clauses.append(f"{column} = %s")
                params.append(value)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(int(limit), 500)))
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"""
                    SELECT payload_json
                    FROM product_audit_events_v2
                    {where}
                    ORDER BY created_at DESC
                    LIMIT %s
                    """,
                    params,
                )
                rows = cursor.fetchall()
        return [dict(row[0]) for row in rows]


def _build_product_audit_store_v2() -> ProductAuditStoreV2:
    from app.developer.storage import get_custom_store

    custom_store = get_custom_store("product_audit")
    if custom_store is not None:
        return custom_store

    backend = (
        os.getenv("PRODUCT_AUDIT_V2_STORE_BACKEND")
        or os.getenv("TABLE_V2_STORE_BACKEND")
        or "sqlite"
    ).strip().lower()
    if backend == "memory":
        return InMemoryProductAuditStoreV2()
    if backend == "postgres":
        dsn = (
            os.getenv("PRODUCT_AUDIT_V2_POSTGRES_DSN")
            or os.getenv("TABLE_V2_POSTGRES_DSN")
            or ""
        ).strip()
        if dsn:
            return PostgresProductAuditStoreV2(dsn=dsn)
        return PostgresProductAuditStoreV2(
            connect_kwargs={
                "host": os.getenv("TABLE_V2_POSTGRES_HOST", "127.0.0.1"),
                "port": int(os.getenv("TABLE_V2_POSTGRES_PORT", "5432")),
                "dbname": os.getenv("TABLE_V2_POSTGRES_DB", "postgres"),
                "user": os.getenv("TABLE_V2_POSTGRES_USER", "postgres"),
                "password": os.getenv("TABLE_V2_POSTGRES_PASSWORD", ""),
            }
        )
    path = os.getenv("PRODUCT_AUDIT_V2_SQLITE_PATH") or str(
        DEFAULT_PRODUCT_AUDIT_DB_PATH
    )
    return SqliteProductAuditStoreV2(path)


_product_audit_store_v2: ProductAuditStoreV2 | None = None
_product_audit_store_v2_lock = Lock()


def get_product_audit_store_v2() -> ProductAuditStoreV2:
    from app.developer.storage import get_custom_store

    custom_store = get_custom_store("product_audit")
    if custom_store is not None:
        return custom_store

    global _product_audit_store_v2
    if _product_audit_store_v2 is None:
        with _product_audit_store_v2_lock:
            if _product_audit_store_v2 is None:
                _product_audit_store_v2 = _build_product_audit_store_v2()
    return _product_audit_store_v2


def reset_product_audit_store_v2(
    store: ProductAuditStoreV2 | None = None,
) -> ProductAuditStoreV2:
    global _product_audit_store_v2
    with _product_audit_store_v2_lock:
        _product_audit_store_v2 = store or _build_product_audit_store_v2()
        return _product_audit_store_v2
