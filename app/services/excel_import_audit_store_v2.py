from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from threading import Lock
from typing import Any

try:
    import psycopg2
    from psycopg2.extras import Json
except ImportError:  # pragma: no cover - optional in local SQLite-only environments
    psycopg2 = None
    Json = None


DEFAULT_EXCEL_IMPORT_AUDIT_DB_PATH = str(
    Path(__file__).resolve().parents[2] / ".runtime" / "excel_import_audit.sqlite3"
)

_postgres_store: PostgresExcelImportAuditStoreV2 | None = None
_postgres_store_lock = Lock()


class ExcelImportAuditStoreError(RuntimeError):
    pass


def excel_import_audit_db_path() -> str:
    return os.getenv("EXCEL_IMPORT_AUDIT_DB_PATH") or DEFAULT_EXCEL_IMPORT_AUDIT_DB_PATH


def _store_backend() -> str:
    return (
        os.getenv("EXCEL_IMPORT_AUDIT_STORE_BACKEND")
        or os.getenv("TABLE_V2_STORE_BACKEND")
        or "sqlite"
    ).strip().lower()


def connect_excel_import_audit_db() -> sqlite3.Connection:
    db_path = excel_import_audit_db_path()
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS excel_import_audit_events (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            actor_user_id TEXT NOT NULL,
            workspace_id TEXT,
            action TEXT NOT NULL,
            filename TEXT NOT NULL,
            ok INTEGER NOT NULL,
            reason TEXT,
            warning_count INTEGER NOT NULL DEFAULT 0,
            payload_json TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_excel_import_audit_actor_created
        ON excel_import_audit_events(actor_user_id, created_at DESC)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_excel_import_audit_workspace_action
        ON excel_import_audit_events(actor_user_id, workspace_id, action, created_at DESC)
        """
    )
    return conn


class PostgresExcelImportAuditStoreV2:
    def __init__(
        self,
        *,
        dsn: str | None = None,
        connect_kwargs: dict[str, Any] | None = None,
    ):
        if psycopg2 is None or Json is None:
            raise RuntimeError("psycopg2 is required for PostgreSQL Excel import audit storage")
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
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS excel_import_audit_events_v2 (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    actor_user_id TEXT NOT NULL,
                    workspace_id TEXT,
                    action TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    ok BOOLEAN NOT NULL,
                    reason TEXT,
                    warning_count INTEGER NOT NULL DEFAULT 0,
                    payload_json JSONB NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_excel_import_audit_v2_actor_created
                ON excel_import_audit_events_v2(actor_user_id, created_at DESC)
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_excel_import_audit_v2_workspace_action
                ON excel_import_audit_events_v2(
                    actor_user_id,
                    workspace_id,
                    action,
                    created_at DESC
                )
                """
            )

    def health(self) -> None:
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM excel_import_audit_events_v2 LIMIT 1")

    def persist(self, event: dict[str, Any]) -> None:
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO excel_import_audit_events_v2 (
                    id,
                    created_at,
                    actor_user_id,
                    workspace_id,
                    action,
                    filename,
                    ok,
                    reason,
                    warning_count,
                    payload_json
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    created_at = EXCLUDED.created_at,
                    actor_user_id = EXCLUDED.actor_user_id,
                    workspace_id = EXCLUDED.workspace_id,
                    action = EXCLUDED.action,
                    filename = EXCLUDED.filename,
                    ok = EXCLUDED.ok,
                    reason = EXCLUDED.reason,
                    warning_count = EXCLUDED.warning_count,
                    payload_json = EXCLUDED.payload_json
                """,
                (
                    event["id"],
                    event["createdAt"],
                    event["actorUserId"],
                    event.get("workspaceId"),
                    event["action"],
                    event["filename"],
                    bool(event.get("ok")),
                    event.get("reason"),
                    int((event.get("warningSummary") or {}).get("count") or 0),
                    Json(event),
                ),
            )

    def load(
        self,
        *,
        actor_user_id: str,
        workspace_id: str | None,
        action: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        clauses = ["actor_user_id = %s"]
        params: list[Any] = [actor_user_id]
        if workspace_id:
            clauses.append("workspace_id = %s")
            params.append(workspace_id)
        if action:
            clauses.append("action = %s")
            params.append(action)
        params.append(limit)
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT payload_json
                FROM excel_import_audit_events_v2
                WHERE {' AND '.join(clauses)}
                ORDER BY created_at DESC, id DESC
                LIMIT %s
                """,
                params,
            )
            rows = cursor.fetchall()
        events: list[dict[str, Any]] = []
        for row in rows:
            payload = row[0]
            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except json.JSONDecodeError:
                    continue
            if isinstance(payload, dict):
                events.append(deepcopy(payload))
        return events

    def clear(self) -> None:
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("DELETE FROM excel_import_audit_events_v2")


def _build_postgres_store() -> PostgresExcelImportAuditStoreV2:
    dsn = (
        os.getenv("EXCEL_IMPORT_AUDIT_POSTGRES_DSN")
        or os.getenv("TABLE_V2_POSTGRES_DSN")
        or ""
    ).strip() or None
    connect_kwargs = {
        "host": os.getenv("EXCEL_IMPORT_AUDIT_POSTGRES_HOST")
        or os.getenv("TABLE_V2_POSTGRES_HOST", "127.0.0.1"),
        "port": int(
            os.getenv("EXCEL_IMPORT_AUDIT_POSTGRES_PORT")
            or os.getenv("TABLE_V2_POSTGRES_PORT", "5432")
        ),
        "dbname": os.getenv("EXCEL_IMPORT_AUDIT_POSTGRES_DB")
        or os.getenv("TABLE_V2_POSTGRES_DB", "postgres"),
        "user": os.getenv("EXCEL_IMPORT_AUDIT_POSTGRES_USER")
        or os.getenv("TABLE_V2_POSTGRES_USER", "postgres"),
        "password": os.getenv("EXCEL_IMPORT_AUDIT_POSTGRES_PASSWORD")
        or os.getenv("TABLE_V2_POSTGRES_PASSWORD", ""),
    }
    return PostgresExcelImportAuditStoreV2(dsn=dsn, connect_kwargs=connect_kwargs)


def _get_postgres_store() -> PostgresExcelImportAuditStoreV2:
    global _postgres_store
    if _postgres_store is None:
        with _postgres_store_lock:
            if _postgres_store is None:
                _postgres_store = _build_postgres_store()
    return _postgres_store


def reset_excel_import_audit_store_v2() -> None:
    global _postgres_store
    with _postgres_store_lock:
        _postgres_store = None
    if _store_backend() == "postgres":
        _get_postgres_store()


def health_excel_import_audit_store_v2() -> None:
    if _store_backend() == "postgres":
        _get_postgres_store().health()
        return
    with connect_excel_import_audit_db() as conn:
        conn.execute("SELECT 1 FROM excel_import_audit_events LIMIT 1")


def _postgres_call(action):
    try:
        return action()
    except Exception as exc:
        if psycopg2 is not None and isinstance(exc, psycopg2.Error):
            raise ExcelImportAuditStoreError("PostgreSQL Excel import audit storage failed") from exc
        raise


def persist_excel_import_audit_event(event: dict[str, Any]) -> None:
    if _store_backend() == "postgres":
        _postgres_call(lambda: _get_postgres_store().persist(event))
        return
    with connect_excel_import_audit_db() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO excel_import_audit_events (
                id,
                created_at,
                actor_user_id,
                workspace_id,
                action,
                filename,
                ok,
                reason,
                warning_count,
                payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event["id"],
                event["createdAt"],
                event["actorUserId"],
                event.get("workspaceId"),
                event["action"],
                event["filename"],
                1 if event.get("ok") else 0,
                event.get("reason"),
                int((event.get("warningSummary") or {}).get("count") or 0),
                json.dumps(event, ensure_ascii=False, separators=(",", ":")),
            ),
        )


def load_excel_import_audit_events(
    *,
    actor_user_id: str,
    workspace_id: str | None,
    action: str | None,
    limit: int,
) -> list[dict[str, Any]]:
    if _store_backend() == "postgres":
        return _postgres_call(
            lambda: _get_postgres_store().load(
                actor_user_id=actor_user_id,
                workspace_id=workspace_id,
                action=action,
                limit=limit,
            )
        )
    clauses = ["actor_user_id = ?"]
    params: list[Any] = [actor_user_id]
    if workspace_id:
        clauses.append("workspace_id = ?")
        params.append(workspace_id)
    if action:
        clauses.append("action = ?")
        params.append(action)
    params.append(limit)
    with connect_excel_import_audit_db() as conn:
        rows = conn.execute(
            f"""
            SELECT payload_json
            FROM excel_import_audit_events
            WHERE {' AND '.join(clauses)}
            ORDER BY created_at DESC, rowid DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
    events: list[dict[str, Any]] = []
    for row in rows:
        try:
            payload = json.loads(row["payload_json"])
        except (TypeError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict):
            events.append(payload)
    return events


def clear_excel_import_audit_events() -> None:
    if _store_backend() == "postgres":
        _postgres_call(lambda: _get_postgres_store().clear())
        return
    with connect_excel_import_audit_db() as conn:
        conn.execute("DELETE FROM excel_import_audit_events")
