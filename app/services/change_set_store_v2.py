from __future__ import annotations

import json
import os
import sqlite3
from threading import Lock
from abc import ABC, abstractmethod
from contextlib import closing, contextmanager
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterator

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:  # pragma: no cover - optional in lightweight environments
    psycopg2 = None
    RealDictCursor = None

from app.table_engine_v2.store import DEFAULT_SQLITE_DB_PATH


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _json_loads(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    loaded = json.loads(value)
    return loaded if isinstance(loaded, dict) else {}


class ChangeSetStoreV2(ABC):
    @abstractmethod
    def save(self, change_set: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def get(self, change_set_id: str) -> dict[str, Any] | None:
        raise NotImplementedError

    @abstractmethod
    def list_for_table(
        self,
        table_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        raise NotImplementedError

    @abstractmethod
    def count_for_table(self, table_id: str, *, status: str | None = None) -> int:
        raise NotImplementedError

    @abstractmethod
    def delete_for_table(self, table_id: str) -> int:
        raise NotImplementedError

    @abstractmethod
    def reset(self) -> None:
        raise NotImplementedError


class InMemoryChangeSetStoreV2(ChangeSetStoreV2):
    def __init__(self):
        self._items: dict[str, dict[str, Any]] = {}

    def save(self, change_set: dict[str, Any]) -> dict[str, Any]:
        self._items[str(change_set["changeSetId"])] = deepcopy(change_set)
        return deepcopy(change_set)

    def get(self, change_set_id: str) -> dict[str, Any] | None:
        item = self._items.get(change_set_id)
        return deepcopy(item) if item is not None else None

    def list_for_table(
        self,
        table_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        bounded_offset = max(0, int(offset))
        items = [
            item
            for item in self._items.values()
            if str(item.get("tableId") or "") == table_id
            and (status is None or str(item.get("status") or "") == status)
        ]
        items.sort(key=lambda item: str(item.get("updatedAt") or ""), reverse=True)
        return deepcopy(items[bounded_offset : bounded_offset + bounded])

    def count_for_table(self, table_id: str, *, status: str | None = None) -> int:
        return sum(
            1
            for item in self._items.values()
            if str(item.get("tableId") or "") == table_id
            and (status is None or str(item.get("status") or "") == status)
        )

    def delete_for_table(self, table_id: str) -> int:
        matching_ids = [
            change_set_id
            for change_set_id, item in self._items.items()
            if str(item.get("tableId") or "") == table_id
        ]
        for change_set_id in matching_ids:
            self._items.pop(change_set_id, None)
        return len(matching_ids)

    def reset(self) -> None:
        self._items.clear()


class SqliteChangeSetStoreV2(ChangeSetStoreV2):
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.row_factory = sqlite3.Row
            yield conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS table_change_sets (
                    change_set_id TEXT PRIMARY KEY,
                    table_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    approval_state TEXT NOT NULL,
                    created_by TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    change_set_json TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_table_change_sets_table_updated
                ON table_change_sets(table_id, updated_at DESC);
                """
            )

    def save(self, change_set: dict[str, Any]) -> dict[str, Any]:
        change_set_id = str(change_set.get("changeSetId") or "").strip()
        table_id = str(change_set.get("tableId") or "").strip()
        if not change_set_id or not table_id:
            raise ValueError("changeSetId and tableId are required")
        created_by = change_set.get("createdBy")
        created_by_id = (
            str(created_by.get("id") or "")
            if isinstance(created_by, dict)
            else ""
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO table_change_sets (
                    change_set_id,
                    table_id,
                    status,
                    approval_state,
                    created_by,
                    updated_at,
                    change_set_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(change_set_id) DO UPDATE SET
                    table_id = excluded.table_id,
                    status = excluded.status,
                    approval_state = excluded.approval_state,
                    created_by = excluded.created_by,
                    updated_at = excluded.updated_at,
                    change_set_json = excluded.change_set_json
                """,
                (
                    change_set_id,
                    table_id,
                    str(change_set.get("status") or ""),
                    str(change_set.get("approvalState") or ""),
                    created_by_id,
                    str(change_set.get("updatedAt") or ""),
                    _json_dumps(change_set),
                ),
            )
        return deepcopy(change_set)

    def get(self, change_set_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT change_set_json
                FROM table_change_sets
                WHERE change_set_id = ?
                """,
                (change_set_id,),
            ).fetchone()
        return _json_loads(row["change_set_json"]) if row is not None else None

    def list_for_table(
        self,
        table_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        bounded_offset = max(0, int(offset))
        status_clause = " AND status = ?" if status is not None else ""
        params: list[Any] = [table_id]
        if status is not None:
            params.append(status)
        params.extend([bounded, bounded_offset])
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT change_set_json
                FROM table_change_sets
                WHERE table_id = ?
                {status_clause}
                ORDER BY updated_at DESC, change_set_id DESC
                LIMIT ?
                OFFSET ?
                """,
                params,
            ).fetchall()
        return [_json_loads(row["change_set_json"]) for row in rows]

    def count_for_table(self, table_id: str, *, status: str | None = None) -> int:
        status_clause = " AND status = ?" if status is not None else ""
        params: list[Any] = [table_id]
        if status is not None:
            params.append(status)
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT COUNT(*) AS count FROM table_change_sets WHERE table_id = ?{status_clause}",
                params,
            ).fetchone()
        return int(row["count"] if row is not None else 0)

    def delete_for_table(self, table_id: str) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM table_change_sets WHERE table_id = ?",
                (table_id,),
            )
            return max(0, int(cursor.rowcount))

    def reset(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM table_change_sets")


class PostgresChangeSetStoreV2(ChangeSetStoreV2):
    def __init__(
        self,
        *,
        dsn: str | None = None,
        connect_kwargs: dict[str, Any] | None = None,
    ):
        if psycopg2 is None:
            raise RuntimeError("psycopg2 is required for PostgresChangeSetStoreV2")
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
                    CREATE TABLE IF NOT EXISTS table_change_sets (
                        change_set_id TEXT PRIMARY KEY,
                        table_id TEXT NOT NULL,
                        status TEXT NOT NULL,
                        approval_state TEXT NOT NULL,
                        created_by TEXT NOT NULL,
                        updated_at TIMESTAMPTZ NOT NULL,
                        change_set_json JSONB NOT NULL
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_table_change_sets_table_updated
                    ON table_change_sets(table_id, updated_at DESC)
                    """
                )

    def save(self, change_set: dict[str, Any]) -> dict[str, Any]:
        change_set_id = str(change_set.get("changeSetId") or "").strip()
        table_id = str(change_set.get("tableId") or "").strip()
        if not change_set_id or not table_id:
            raise ValueError("changeSetId and tableId are required")
        created_by = change_set.get("createdBy")
        created_by_id = (
            str(created_by.get("id") or "")
            if isinstance(created_by, dict)
            else ""
        )
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO table_change_sets (
                        change_set_id,
                        table_id,
                        status,
                        approval_state,
                        created_by,
                        updated_at,
                        change_set_json
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)
                    ON CONFLICT (change_set_id) DO UPDATE SET
                        table_id = EXCLUDED.table_id,
                        status = EXCLUDED.status,
                        approval_state = EXCLUDED.approval_state,
                        created_by = EXCLUDED.created_by,
                        updated_at = EXCLUDED.updated_at,
                        change_set_json = EXCLUDED.change_set_json
                    """,
                    (
                        change_set_id,
                        table_id,
                        str(change_set.get("status") or ""),
                        str(change_set.get("approvalState") or ""),
                        created_by_id,
                        str(change_set.get("updatedAt") or ""),
                        _json_dumps(change_set),
                    ),
                )
        return deepcopy(change_set)

    def get(self, change_set_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT change_set_json
                    FROM table_change_sets
                    WHERE change_set_id = %s
                    """,
                    (change_set_id,),
                )
                row = cur.fetchone()
        if row is None:
            return None
        value = row["change_set_json"]
        return deepcopy(value) if isinstance(value, dict) else _json_loads(str(value))

    def list_for_table(
        self,
        table_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        bounded_offset = max(0, int(offset))
        status_clause = " AND status = %s" if status is not None else ""
        params: list[Any] = [table_id]
        if status is not None:
            params.append(status)
        params.extend([bounded, bounded_offset])
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    f"""
                    SELECT change_set_json
                    FROM table_change_sets
                    WHERE table_id = %s
                    {status_clause}
                    ORDER BY updated_at DESC, change_set_id DESC
                    LIMIT %s
                    OFFSET %s
                    """,
                    params,
                )
                rows = cur.fetchall()
        items: list[dict[str, Any]] = []
        for row in rows:
            value = row["change_set_json"]
            items.append(
                deepcopy(value) if isinstance(value, dict) else _json_loads(str(value))
            )
        return items

    def count_for_table(self, table_id: str, *, status: str | None = None) -> int:
        status_clause = " AND status = %s" if status is not None else ""
        params: list[Any] = [table_id]
        if status is not None:
            params.append(status)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT COUNT(*) FROM table_change_sets WHERE table_id = %s{status_clause}",
                    params,
                )
                row = cur.fetchone()
        return int(row[0] if row else 0)

    def delete_for_table(self, table_id: str) -> int:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM table_change_sets WHERE table_id = %s",
                    (table_id,),
                )
                return max(0, int(cur.rowcount))

    def reset(self) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM table_change_sets")


def _default_sqlite_path() -> str:
    configured = (os.getenv("CHANGE_SET_V2_SQLITE_PATH") or "").strip()
    if configured:
        return configured
    return os.getenv("TABLE_V2_SQLITE_PATH") or str(DEFAULT_SQLITE_DB_PATH)


def build_change_set_store_v2() -> ChangeSetStoreV2:
    from app.developer.storage import get_custom_store

    custom_store = get_custom_store("change_set")
    if custom_store is not None:
        return custom_store

    backend = (os.getenv("CHANGE_SET_V2_STORE_BACKEND") or "").strip().lower()
    if not backend:
        backend = (os.getenv("TABLE_V2_STORE_BACKEND") or "").strip().lower()
    if not backend:
        if os.getenv("TABLE_V2_POSTGRES_DSN") or os.getenv("TABLE_V2_POSTGRES_HOST"):
            backend = "postgres"
        else:
            backend = "sqlite"

    if backend == "memory":
        return InMemoryChangeSetStoreV2()
    if backend == "postgres":
        dsn = (os.getenv("CHANGE_SET_V2_POSTGRES_DSN") or "").strip()
        dsn = dsn or (os.getenv("TABLE_V2_POSTGRES_DSN") or "").strip()
        if dsn:
            return PostgresChangeSetStoreV2(dsn=dsn)
        connect_kwargs = {
            "host": os.getenv("CHANGE_SET_V2_POSTGRES_HOST")
            or os.getenv("TABLE_V2_POSTGRES_HOST", "127.0.0.1"),
            "port": int(
                os.getenv("CHANGE_SET_V2_POSTGRES_PORT")
                or os.getenv("TABLE_V2_POSTGRES_PORT", "5432")
            ),
            "dbname": os.getenv("CHANGE_SET_V2_POSTGRES_DB")
            or os.getenv("TABLE_V2_POSTGRES_DB", "postgres"),
            "user": os.getenv("CHANGE_SET_V2_POSTGRES_USER")
            or os.getenv("TABLE_V2_POSTGRES_USER", "postgres"),
            "password": os.getenv("CHANGE_SET_V2_POSTGRES_PASSWORD")
            or os.getenv("TABLE_V2_POSTGRES_PASSWORD", ""),
        }
        return PostgresChangeSetStoreV2(connect_kwargs=connect_kwargs)
    return SqliteChangeSetStoreV2(_default_sqlite_path())


_change_set_store_v2: ChangeSetStoreV2 | None = None
_change_set_store_v2_lock = Lock()


def get_change_set_store_v2() -> ChangeSetStoreV2:
    from app.developer.storage import get_custom_store

    custom_store = get_custom_store("change_set")
    if custom_store is not None:
        return custom_store

    global _change_set_store_v2
    if _change_set_store_v2 is None:
        with _change_set_store_v2_lock:
            if _change_set_store_v2 is None:
                _change_set_store_v2 = build_change_set_store_v2()
    return _change_set_store_v2


def reset_change_set_store_v2(
    store: ChangeSetStoreV2 | None = None,
) -> ChangeSetStoreV2:
    global _change_set_store_v2
    with _change_set_store_v2_lock:
        if store is not None:
            _change_set_store_v2 = store
        elif _change_set_store_v2 is None:
            _change_set_store_v2 = build_change_set_store_v2()
        else:
            _change_set_store_v2.reset()
        return _change_set_store_v2
