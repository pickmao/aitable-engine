from __future__ import annotations

import json
import logging
import os
import sqlite3
from threading import Lock
import threading
import uuid
from abc import ABC, abstractmethod
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:  # pragma: no cover
    psycopg2 = None
    RealDictCursor = None

from app.services.table_store_provider_v2 import get_table_store_v2
from app.table_engine_v2.store import DEFAULT_SQLITE_DB_PATH


logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _json_loads(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return deepcopy(value)
    loaded = json.loads(str(value)) if value else {}
    return loaded if isinstance(loaded, dict) else {}


def _retention_limit() -> int:
    try:
        return max(100, int(os.getenv("TABLE_EVENT_V2_RETENTION_PER_TABLE") or 1000))
    except ValueError:
        return 1000


def _normalize_event(event: dict[str, Any], sequence: int) -> dict[str, Any]:
    normalized = deepcopy(event)
    normalized["sequence"] = int(sequence)
    normalized.setdefault("eventId", f"evt_{uuid.uuid4().hex}")
    normalized.setdefault("occurredAt", _now_iso())
    return normalized


class TableEventStoreV2(ABC):
    @abstractmethod
    def health(self) -> None: ...

    @abstractmethod
    def append(self, event: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    def list_after(self, table_id: str, after_sequence: int, *, limit: int = 100) -> list[dict[str, Any]]: ...

    @abstractmethod
    def latest_sequence(self, table_id: str) -> int: ...

    @abstractmethod
    def oldest_sequence(self, table_id: str) -> int | None: ...

    @abstractmethod
    def reset(self) -> None: ...


class InMemoryTableEventStoreV2(TableEventStoreV2):
    def __init__(self, *, retention: int | None = None):
        self.retention = retention or _retention_limit()
        self._sequence = 0
        self._items: list[dict[str, Any]] = []
        self._lock = threading.RLock()

    def health(self) -> None:
        return None

    def append(self, event: dict[str, Any]) -> dict[str, Any]:
        table_id = str(event.get("tableId") or "").strip()
        if not table_id:
            raise ValueError("tableId is required")
        with self._lock:
            self._sequence += 1
            item = _normalize_event(event, self._sequence)
            self._items.append(item)
            matches = [index for index, value in enumerate(self._items) if value.get("tableId") == table_id]
            for index in reversed(matches[: max(0, len(matches) - self.retention)]):
                self._items.pop(index)
            return deepcopy(item)

    def list_after(self, table_id: str, after_sequence: int, *, limit: int = 100) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 500))
        with self._lock:
            items = [
                item for item in self._items
                if item.get("tableId") == table_id and int(item.get("sequence") or 0) > int(after_sequence)
            ]
            return deepcopy(items[:bounded])

    def latest_sequence(self, table_id: str) -> int:
        with self._lock:
            return max((int(item["sequence"]) for item in self._items if item.get("tableId") == table_id), default=0)

    def oldest_sequence(self, table_id: str) -> int | None:
        with self._lock:
            values = [int(item["sequence"]) for item in self._items if item.get("tableId") == table_id]
            return min(values) if values else None

    def reset(self) -> None:
        with self._lock:
            self._items.clear()
            self._sequence = 0


class SqliteTableEventStoreV2(TableEventStoreV2):
    def __init__(self, db_path: str | Path, *, retention: int | None = None):
        self.db_path = Path(db_path)
        self.retention = retention or _retention_limit()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS table_events_v2 (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    table_id TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    event_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_table_events_v2_table_sequence
                ON table_events_v2(table_id, sequence);
            """)

    def health(self) -> None:
        with self._connect() as conn:
            conn.execute("SELECT 1").fetchone()

    def append(self, event: dict[str, Any]) -> dict[str, Any]:
        table_id = str(event.get("tableId") or "").strip()
        if not table_id:
            raise ValueError("tableId is required")
        base = deepcopy(event)
        base.setdefault("eventId", f"evt_{uuid.uuid4().hex}")
        base.setdefault("occurredAt", _now_iso())
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO table_events_v2 (event_id, table_id, occurred_at, event_json) VALUES (?, ?, ?, ?)",
                (base["eventId"], table_id, base["occurredAt"], _json_dumps(base)),
            )
            sequence = int(cursor.lastrowid)
            threshold = conn.execute(
                "SELECT sequence FROM table_events_v2 WHERE table_id = ? ORDER BY sequence DESC LIMIT 1 OFFSET ?",
                (table_id, self.retention - 1),
            ).fetchone()
            if threshold is not None:
                conn.execute("DELETE FROM table_events_v2 WHERE table_id = ? AND sequence < ?", (table_id, threshold["sequence"]))
        return _normalize_event(base, sequence)

    def list_after(self, table_id: str, after_sequence: int, *, limit: int = 100) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 500))
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT sequence, event_json FROM table_events_v2 WHERE table_id = ? AND sequence > ? ORDER BY sequence ASC LIMIT ?",
                (table_id, int(after_sequence), bounded),
            ).fetchall()
        return [_normalize_event(_json_loads(row["event_json"]), row["sequence"]) for row in rows]

    def latest_sequence(self, table_id: str) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT MAX(sequence) AS value FROM table_events_v2 WHERE table_id = ?", (table_id,)).fetchone()
        return int(row["value"] or 0)

    def oldest_sequence(self, table_id: str) -> int | None:
        with self._connect() as conn:
            row = conn.execute("SELECT MIN(sequence) AS value FROM table_events_v2 WHERE table_id = ?", (table_id,)).fetchone()
        return int(row["value"]) if row["value"] is not None else None

    def reset(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM table_events_v2")


class PostgresTableEventStoreV2(TableEventStoreV2):
    def __init__(self, *, dsn: str | None = None, connect_kwargs: dict[str, Any] | None = None, retention: int | None = None):
        if psycopg2 is None:
            raise RuntimeError("psycopg2 is required for PostgresTableEventStoreV2")
        self.dsn = dsn
        self.connect_kwargs = deepcopy(connect_kwargs or {})
        self.retention = retention or _retention_limit()
        self._init_db()

    @contextmanager
    def _connect(self):
        conn = psycopg2.connect(self.dsn) if self.dsn else psycopg2.connect(**self.connect_kwargs)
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
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS table_events_v2 (
                        sequence BIGSERIAL PRIMARY KEY,
                        event_id TEXT NOT NULL UNIQUE,
                        table_id TEXT NOT NULL,
                        occurred_at TIMESTAMPTZ NOT NULL,
                        event_json JSONB NOT NULL
                    )
                """)
                cur.execute("CREATE INDEX IF NOT EXISTS idx_table_events_v2_table_sequence ON table_events_v2(table_id, sequence)")

    def health(self) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()

    def append(self, event: dict[str, Any]) -> dict[str, Any]:
        table_id = str(event.get("tableId") or "").strip()
        if not table_id:
            raise ValueError("tableId is required")
        base = deepcopy(event)
        base.setdefault("eventId", f"evt_{uuid.uuid4().hex}")
        base.setdefault("occurredAt", _now_iso())
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO table_events_v2 (event_id, table_id, occurred_at, event_json) VALUES (%s, %s, %s, %s::jsonb) RETURNING sequence",
                    (base["eventId"], table_id, base["occurredAt"], _json_dumps(base)),
                )
                sequence = int(cur.fetchone()[0])
                cur.execute(
                    "SELECT sequence FROM table_events_v2 WHERE table_id = %s ORDER BY sequence DESC LIMIT 1 OFFSET %s",
                    (table_id, self.retention - 1),
                )
                threshold = cur.fetchone()
                if threshold:
                    cur.execute("DELETE FROM table_events_v2 WHERE table_id = %s AND sequence < %s", (table_id, threshold[0]))
        return _normalize_event(base, sequence)

    def list_after(self, table_id: str, after_sequence: int, *, limit: int = 100) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 500))
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT sequence, event_json FROM table_events_v2 WHERE table_id = %s AND sequence > %s ORDER BY sequence ASC LIMIT %s",
                    (table_id, int(after_sequence), bounded),
                )
                rows = cur.fetchall()
        return [_normalize_event(_json_loads(row["event_json"]), row["sequence"]) for row in rows]

    def latest_sequence(self, table_id: str) -> int:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT MAX(sequence) FROM table_events_v2 WHERE table_id = %s", (table_id,))
                row = cur.fetchone()
        return int(row[0] or 0)

    def oldest_sequence(self, table_id: str) -> int | None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT MIN(sequence) FROM table_events_v2 WHERE table_id = %s", (table_id,))
                row = cur.fetchone()
        return int(row[0]) if row and row[0] is not None else None

    def reset(self) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM table_events_v2")


def build_table_event_store_v2() -> TableEventStoreV2:
    from app.developer.storage import get_custom_store

    custom_store = get_custom_store("table_event")
    if custom_store is not None:
        return custom_store

    backend = (os.getenv("TABLE_EVENT_V2_STORE_BACKEND") or os.getenv("TABLE_V2_STORE_BACKEND") or "").strip().lower()
    if not backend:
        backend = "postgres" if os.getenv("TABLE_V2_POSTGRES_DSN") or os.getenv("TABLE_V2_POSTGRES_HOST") else "sqlite"
    if backend == "memory":
        return InMemoryTableEventStoreV2()
    if backend == "postgres":
        dsn = (os.getenv("TABLE_EVENT_V2_POSTGRES_DSN") or os.getenv("TABLE_V2_POSTGRES_DSN") or "").strip()
        if dsn:
            return PostgresTableEventStoreV2(dsn=dsn)
        return PostgresTableEventStoreV2(connect_kwargs={
            "host": os.getenv("TABLE_EVENT_V2_POSTGRES_HOST") or os.getenv("TABLE_V2_POSTGRES_HOST", "127.0.0.1"),
            "port": int(os.getenv("TABLE_EVENT_V2_POSTGRES_PORT") or os.getenv("TABLE_V2_POSTGRES_PORT", "5432")),
            "dbname": os.getenv("TABLE_EVENT_V2_POSTGRES_DB") or os.getenv("TABLE_V2_POSTGRES_DB", "postgres"),
            "user": os.getenv("TABLE_EVENT_V2_POSTGRES_USER") or os.getenv("TABLE_V2_POSTGRES_USER", "postgres"),
            "password": os.getenv("TABLE_EVENT_V2_POSTGRES_PASSWORD") or os.getenv("TABLE_V2_POSTGRES_PASSWORD", ""),
        })
    sqlite_path = os.getenv("TABLE_EVENT_V2_SQLITE_PATH") or os.getenv("TABLE_V2_SQLITE_PATH") or str(DEFAULT_SQLITE_DB_PATH)
    return SqliteTableEventStoreV2(sqlite_path)


_table_event_store_v2: TableEventStoreV2 | None = None
_table_event_store_v2_lock = Lock()


def get_table_event_store_v2() -> TableEventStoreV2:
    from app.developer.storage import get_custom_store

    custom_store = get_custom_store("table_event")
    if custom_store is not None:
        return custom_store

    global _table_event_store_v2
    if _table_event_store_v2 is None:
        with _table_event_store_v2_lock:
            if _table_event_store_v2 is None:
                _table_event_store_v2 = build_table_event_store_v2()
    return _table_event_store_v2


def reset_table_event_store_v2(store: TableEventStoreV2 | None = None) -> TableEventStoreV2:
    global _table_event_store_v2
    with _table_event_store_v2_lock:
        if store is not None:
            _table_event_store_v2 = store
        elif _table_event_store_v2 is None:
            _table_event_store_v2 = build_table_event_store_v2()
        else:
            _table_event_store_v2.reset()
        return _table_event_store_v2


def affected_refs_from_ops_v2(ops: list[dict[str, Any]] | None) -> list[str]:
    refs: list[str] = []
    for op in ops or []:
        name = str(op.get("op") or "")
        items = op.get("updates") if name == "batch_update" and isinstance(op.get("updates"), list) else [op]
        for item in items:
            if not isinstance(item, dict):
                continue
            target = item.get("target") if isinstance(item.get("target"), dict) else {}
            row_id = str(target.get("value") or item.get("row_id") or item.get("rowId") or "").strip()
            column_key = str(item.get("column_key") or item.get("columnKey") or "").strip()
            refs.append(f"{row_id}.{column_key}" if row_id and column_key else f"row:{row_id}" if row_id else f"column:{column_key}" if column_key else f"op:{name or 'unknown'}")
    return list(dict.fromkeys(refs))


def _table_context(table_id: str, meta: dict[str, Any] | None) -> tuple[str | None, str | None]:
    metadata = get_table_store_v2().get_table_metadata(table_id) or {}
    source = metadata.get("source") if isinstance(metadata.get("source"), dict) else {}
    details = meta or {}
    workspace_id = str(details.get("workspaceId") or source.get("workspaceId") or "").strip() or None
    conversation_id = str(details.get("conversationId") or "").strip() or None
    return workspace_id, conversation_id


def _try_append_event(event: dict[str, Any]) -> dict[str, Any] | None:
    try:
        return get_table_event_store_v2().append(event)
    except Exception:
        logger.exception("table event append failed", extra={"tableId": event.get("tableId"), "type": event.get("type")})
        return None


def publish_change_set_event_v2(change_set: dict[str, Any]) -> dict[str, Any] | None:
    table_id = str(change_set.get("tableId") or "").strip()
    if not table_id:
        return None
    meta = change_set.get("meta") if isinstance(change_set.get("meta"), dict) else {}
    created_by = change_set.get("createdBy") if isinstance(change_set.get("createdBy"), dict) else {}
    workspace_id, conversation_id = _table_context(table_id, meta)
    return _try_append_event({
        "type": "change_set.updated", "tableId": table_id,
        "workspaceId": workspace_id, "conversationId": conversation_id,
        "tableVersion": change_set.get("currentVersion"), "changeSetId": change_set.get("changeSetId"),
        "transactionId": change_set.get("committedTxId"), "status": change_set.get("status"),
        "approvalState": change_set.get("approvalState"), "riskLevel": change_set.get("riskLevel"),
        "affectedRefs": affected_refs_from_ops_v2(change_set.get("ops")),
        "actor": {"type": created_by.get("type") or meta.get("actorType") or "user", "id": created_by.get("id") or meta.get("actorUserId") or ""},
        "source": meta.get("source") or "api",
    })


def publish_table_updated_event_v2(*, table_id: str, table_version: int | None, actor_user_id: str, ops: list[dict[str, Any]] | None, transaction_id: str | None, meta: dict[str, Any] | None = None) -> dict[str, Any] | None:
    details = meta or {}
    workspace_id, conversation_id = _table_context(table_id, details)
    return _try_append_event({
        "type": "table.updated", "tableId": table_id,
        "workspaceId": workspace_id, "conversationId": conversation_id,
        "tableVersion": table_version, "changeSetId": details.get("change_set_id"),
        "transactionId": transaction_id, "status": "committed",
        "approvalState": details.get("approval_state"), "riskLevel": details.get("risk_level"),
        "affectedRefs": affected_refs_from_ops_v2(ops),
        "actor": {"type": details.get("actorType") or ("service" if details.get("source") == "mcp" else "user"), "id": actor_user_id},
        "source": details.get("source") or "api",
    })
