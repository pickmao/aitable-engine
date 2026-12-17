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


DEFAULT_EXCEL_IMPORT_PLAN_DB_PATH = str(
    Path(__file__).resolve().parents[2] / ".runtime" / "excel_import_plans.sqlite3"
)

_postgres_store: PostgresExcelImportPlanStoreV2 | None = None
_postgres_store_lock = Lock()


class ExcelImportPlanStoreError(RuntimeError):
    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason
        self.message = message


def excel_import_plan_db_path() -> str:
    return os.getenv("EXCEL_IMPORT_PLAN_DB_PATH") or DEFAULT_EXCEL_IMPORT_PLAN_DB_PATH


def _store_backend() -> str:
    return (
        os.getenv("EXCEL_IMPORT_PLAN_STORE_BACKEND")
        or os.getenv("TABLE_V2_STORE_BACKEND")
        or "sqlite"
    ).strip().lower()


def connect_excel_import_plan_db() -> sqlite3.Connection:
    db_path = excel_import_plan_db_path()
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS excel_import_plans (
            import_id TEXT PRIMARY KEY,
            plan_version INTEGER NOT NULL,
            status TEXT NOT NULL,
            actor_user_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            filename TEXT NOT NULL,
            file_size_bytes INTEGER NOT NULL,
            sha256 TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            risk_level TEXT NOT NULL,
            requires_owner_approval INTEGER NOT NULL DEFAULT 0,
            idempotency_key TEXT NOT NULL UNIQUE,
            payload_json TEXT NOT NULL,
            content BLOB,
            publish_result_json TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_excel_import_plans_workspace_status
        ON excel_import_plans(workspace_id, status, created_at DESC)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_excel_import_plans_actor_created
        ON excel_import_plans(actor_user_id, created_at DESC)
        """
    )
    return conn


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _load_json(value: Any, default: Any) -> Any:
    if not isinstance(value, str) or not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default


def _record_from_row(row: sqlite3.Row | None, *, include_content: bool) -> dict[str, Any] | None:
    if row is None:
        return None
    plan = _load_json(row["payload_json"], {})
    if not isinstance(plan, dict):
        plan = {}
    record = {
        "plan": plan,
        "publishResult": _load_json(row["publish_result_json"], None),
    }
    if include_content:
        record["content"] = bytes(row["content"] or b"")
    return record


def _postgres_json(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, str):
        return _load_json(value, default)
    return deepcopy(value)


class PostgresExcelImportPlanStoreV2:
    def __init__(
        self,
        *,
        dsn: str | None = None,
        connect_kwargs: dict[str, Any] | None = None,
    ):
        if psycopg2 is None or Json is None:
            raise RuntimeError("psycopg2 is required for PostgreSQL Excel import plan storage")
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
                CREATE TABLE IF NOT EXISTS excel_import_plans_v2 (
                    import_id TEXT PRIMARY KEY,
                    plan_version INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    actor_user_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    file_size_bytes BIGINT NOT NULL,
                    sha256 TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    requires_owner_approval BOOLEAN NOT NULL DEFAULT FALSE,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    payload_json JSONB NOT NULL,
                    content BYTEA,
                    publish_result_json JSONB
                )
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_excel_import_plans_v2_workspace_status
                ON excel_import_plans_v2(workspace_id, status, created_at DESC)
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_excel_import_plans_v2_actor_created
                ON excel_import_plans_v2(actor_user_id, created_at DESC)
                """
            )

    def health(self) -> None:
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM excel_import_plans_v2 LIMIT 1")

    @staticmethod
    def _record(row: tuple[Any, ...] | None, *, include_content: bool) -> dict[str, Any] | None:
        if row is None:
            return None
        record = {
            "plan": _postgres_json(row[0], {}),
            "publishResult": _postgres_json(row[1], None),
        }
        if include_content:
            record["content"] = bytes(row[2] or b"")
        return record

    def create(self, plan: dict[str, Any], content: bytes) -> None:
        source = plan.get("source") if isinstance(plan.get("source"), dict) else {}
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO excel_import_plans_v2 (
                    import_id, plan_version, status, actor_user_id, workspace_id,
                    filename, file_size_bytes, sha256, created_at, updated_at,
                    expires_at, risk_level, requires_owner_approval, idempotency_key,
                    payload_json, content, publish_result_json
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL)
                """,
                (
                    plan["importId"],
                    int(plan["planVersion"]),
                    plan["status"],
                    plan["createdBy"],
                    plan["workspaceId"],
                    source.get("filename") or "import.xlsx",
                    int(source.get("sizeBytes") or len(content)),
                    source.get("sha256") or "",
                    plan["createdAt"],
                    plan["updatedAt"],
                    plan["expiresAt"],
                    plan["riskLevel"],
                    bool(plan.get("requiresOwnerApproval")),
                    plan["idempotencyKey"],
                    Json(plan),
                    psycopg2.Binary(content),
                ),
            )

    def load(self, import_id: str, *, include_content: bool = False) -> dict[str, Any] | None:
        columns = "payload_json, publish_result_json"
        if include_content:
            columns += ", content"
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute(
                f"SELECT {columns} FROM excel_import_plans_v2 WHERE import_id = %s",
                (import_id,),
            )
            row = cursor.fetchone()
        return self._record(row, include_content=include_content)

    def save(
        self,
        plan: dict[str, Any],
        *,
        publish_result: dict[str, Any] | None = None,
        clear_content: bool = False,
    ) -> None:
        assignments = [
            "plan_version = %s",
            "status = %s",
            "updated_at = %s",
            "risk_level = %s",
            "requires_owner_approval = %s",
            "payload_json = %s",
        ]
        params: list[Any] = [
            int(plan["planVersion"]),
            plan["status"],
            plan["updatedAt"],
            plan["riskLevel"],
            bool(plan.get("requiresOwnerApproval")),
            Json(plan),
        ]
        if publish_result is not None:
            assignments.append("publish_result_json = %s")
            params.append(Json(publish_result))
        if clear_content:
            assignments.append("content = NULL")
        params.append(plan["importId"])
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute(
                f"UPDATE excel_import_plans_v2 SET {', '.join(assignments)} WHERE import_id = %s",
                params,
            )
            if cursor.rowcount != 1:
                raise ExcelImportPlanStoreError(
                    "import_plan_not_found",
                    "Import plan does not exist.",
                )

    def claim_for_publish(
        self,
        import_id: str,
        *,
        plan_version: int,
        publishing_at: str,
    ) -> dict[str, Any]:
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT payload_json, publish_result_json, content
                FROM excel_import_plans_v2
                WHERE import_id = %s
                FOR UPDATE
                """,
                (import_id,),
            )
            record = self._record(cursor.fetchone(), include_content=True)
            if record is None:
                raise ExcelImportPlanStoreError(
                    "import_plan_not_found",
                    "Import plan does not exist.",
                )
            plan = record["plan"]
            if int(plan.get("planVersion") or 0) != int(plan_version):
                raise ExcelImportPlanStoreError(
                    "stale_import_plan",
                    "Import plan version is stale.",
                )
            status = str(plan.get("status") or "")
            if status == "published":
                return {**record, "alreadyPublished": True}
            if status == "publishing":
                raise ExcelImportPlanStoreError(
                    "import_publish_in_progress",
                    "Import plan is already publishing.",
                )
            if status not in {"ready_for_review", "approved"}:
                raise ExcelImportPlanStoreError(
                    "import_plan_not_publishable",
                    f"Import plan cannot publish from status {status or 'unknown'}.",
                )
            plan = {
                **plan,
                "status": "publishing",
                "updatedAt": publishing_at,
                "publishingAt": publishing_at,
            }
            cursor.execute(
                """
                UPDATE excel_import_plans_v2
                SET status = %s, updated_at = %s, payload_json = %s
                WHERE import_id = %s
                """,
                ("publishing", publishing_at, Json(plan), import_id),
            )
            return {**record, "plan": plan, "alreadyPublished": False}

    def clear(self) -> None:
        with self._connect() as conn, conn.cursor() as cursor:
            cursor.execute("DELETE FROM excel_import_plans_v2")


def _build_postgres_store() -> PostgresExcelImportPlanStoreV2:
    dsn = (
        os.getenv("EXCEL_IMPORT_PLAN_POSTGRES_DSN")
        or os.getenv("TABLE_V2_POSTGRES_DSN")
        or ""
    ).strip() or None
    connect_kwargs = {
        "host": os.getenv("EXCEL_IMPORT_PLAN_POSTGRES_HOST")
        or os.getenv("TABLE_V2_POSTGRES_HOST", "127.0.0.1"),
        "port": int(
            os.getenv("EXCEL_IMPORT_PLAN_POSTGRES_PORT")
            or os.getenv("TABLE_V2_POSTGRES_PORT", "5432")
        ),
        "dbname": os.getenv("EXCEL_IMPORT_PLAN_POSTGRES_DB")
        or os.getenv("TABLE_V2_POSTGRES_DB", "postgres"),
        "user": os.getenv("EXCEL_IMPORT_PLAN_POSTGRES_USER")
        or os.getenv("TABLE_V2_POSTGRES_USER", "postgres"),
        "password": os.getenv("EXCEL_IMPORT_PLAN_POSTGRES_PASSWORD")
        or os.getenv("TABLE_V2_POSTGRES_PASSWORD", ""),
    }
    return PostgresExcelImportPlanStoreV2(dsn=dsn, connect_kwargs=connect_kwargs)


def _get_postgres_store() -> PostgresExcelImportPlanStoreV2:
    global _postgres_store
    if _postgres_store is None:
        with _postgres_store_lock:
            if _postgres_store is None:
                _postgres_store = _build_postgres_store()
    return _postgres_store


def reset_excel_import_plan_store_v2() -> None:
    global _postgres_store
    with _postgres_store_lock:
        _postgres_store = None
    if _store_backend() == "postgres":
        _get_postgres_store()


def health_excel_import_plan_store_v2() -> None:
    if _store_backend() == "postgres":
        _get_postgres_store().health()
        return
    with connect_excel_import_plan_db() as conn:
        conn.execute("SELECT 1 FROM excel_import_plans LIMIT 1")


def create_excel_import_plan_record(plan: dict[str, Any], content: bytes) -> None:
    if _store_backend() == "postgres":
        _get_postgres_store().create(plan, content)
        return
    source = plan.get("source") if isinstance(plan.get("source"), dict) else {}
    with connect_excel_import_plan_db() as conn:
        conn.execute(
            """
            INSERT INTO excel_import_plans (
                import_id, plan_version, status, actor_user_id, workspace_id,
                filename, file_size_bytes, sha256, created_at, updated_at,
                expires_at, risk_level, requires_owner_approval, idempotency_key,
                payload_json, content, publish_result_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
            """,
            (
                plan["importId"],
                int(plan["planVersion"]),
                plan["status"],
                plan["createdBy"],
                plan["workspaceId"],
                source.get("filename") or "import.xlsx",
                int(source.get("sizeBytes") or len(content)),
                source.get("sha256") or "",
                plan["createdAt"],
                plan["updatedAt"],
                plan["expiresAt"],
                plan["riskLevel"],
                1 if plan.get("requiresOwnerApproval") else 0,
                plan["idempotencyKey"],
                _json_dumps(plan),
                sqlite3.Binary(content),
            ),
        )


def load_excel_import_plan_record(import_id: str, *, include_content: bool = False) -> dict[str, Any] | None:
    if _store_backend() == "postgres":
        return _get_postgres_store().load(import_id, include_content=include_content)
    columns = "payload_json, publish_result_json"
    if include_content:
        columns += ", content"
    with connect_excel_import_plan_db() as conn:
        row = conn.execute(
            f"SELECT {columns} FROM excel_import_plans WHERE import_id = ?",
            (import_id,),
        ).fetchone()
    return _record_from_row(row, include_content=include_content)


def save_excel_import_plan_record(
    plan: dict[str, Any],
    *,
    publish_result: dict[str, Any] | None = None,
    clear_content: bool = False,
) -> None:
    if _store_backend() == "postgres":
        _get_postgres_store().save(
            plan,
            publish_result=publish_result,
            clear_content=clear_content,
        )
        return
    assignments = [
        "plan_version = ?",
        "status = ?",
        "updated_at = ?",
        "risk_level = ?",
        "requires_owner_approval = ?",
        "payload_json = ?",
    ]
    params: list[Any] = [
        int(plan["planVersion"]),
        plan["status"],
        plan["updatedAt"],
        plan["riskLevel"],
        1 if plan.get("requiresOwnerApproval") else 0,
        _json_dumps(plan),
    ]
    if publish_result is not None:
        assignments.append("publish_result_json = ?")
        params.append(_json_dumps(publish_result))
    if clear_content:
        assignments.append("content = NULL")
    params.append(plan["importId"])
    with connect_excel_import_plan_db() as conn:
        cursor = conn.execute(
            f"UPDATE excel_import_plans SET {', '.join(assignments)} WHERE import_id = ?",
            params,
        )
        if cursor.rowcount != 1:
            raise ExcelImportPlanStoreError("import_plan_not_found", "Import plan does not exist.")


def claim_excel_import_plan_for_publish(
    import_id: str,
    *,
    plan_version: int,
    publishing_at: str,
) -> dict[str, Any]:
    if _store_backend() == "postgres":
        return _get_postgres_store().claim_for_publish(
            import_id,
            plan_version=plan_version,
            publishing_at=publishing_at,
        )
    with connect_excel_import_plan_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT payload_json, publish_result_json, content FROM excel_import_plans WHERE import_id = ?",
            (import_id,),
        ).fetchone()
        record = _record_from_row(row, include_content=True)
        if record is None:
            raise ExcelImportPlanStoreError("import_plan_not_found", "Import plan does not exist.")
        plan = record["plan"]
        if int(plan.get("planVersion") or 0) != int(plan_version):
            raise ExcelImportPlanStoreError("stale_import_plan", "Import plan version is stale.")
        status = str(plan.get("status") or "")
        if status == "published":
            conn.commit()
            return {**record, "alreadyPublished": True}
        if status == "publishing":
            raise ExcelImportPlanStoreError("import_publish_in_progress", "Import plan is already publishing.")
        if status not in {"ready_for_review", "approved"}:
            raise ExcelImportPlanStoreError(
                "import_plan_not_publishable",
                f"Import plan cannot publish from status {status or 'unknown'}.",
            )
        plan = {**plan, "status": "publishing", "updatedAt": publishing_at, "publishingAt": publishing_at}
        conn.execute(
            """
            UPDATE excel_import_plans
            SET status = ?, updated_at = ?, payload_json = ?
            WHERE import_id = ?
            """,
            ("publishing", publishing_at, _json_dumps(plan), import_id),
        )
        conn.commit()
        return {**record, "plan": plan, "alreadyPublished": False}


def clear_excel_import_plan_records() -> None:
    if _store_backend() == "postgres":
        _get_postgres_store().clear()
        return
    with connect_excel_import_plan_db() as conn:
        conn.execute("DELETE FROM excel_import_plans")
