from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from typing import Any

try:
    import psycopg2
    from psycopg2.extras import Json, RealDictCursor
except ImportError:  # pragma: no cover - optional dependency in some envs
    psycopg2 = None
    Json = None
    RealDictCursor = None

from app.table_engine import TableDocument
from app.table_engine_v2.row_chunks import apply_locked_row, merge_rows
from app.table_engine_v2.engine import TableEngineV2
from app.table_engine_v2.store_base import SNAPSHOT_INTERVAL, TableStoreV2, _to_iso
from app.table_engine_v2.tx import AppliedTx, EngineResult, Transaction


class PostgresTableStoreV2(TableStoreV2):
    """PostgreSQL 持久化实现：current snapshot + append-only tx log + snapshots."""

    def __init__(
        self,
        *,
        dsn: str | None = None,
        connect_kwargs: dict[str, Any] | None = None,
        engine: TableEngineV2 | None = None,
    ):
        if psycopg2 is None or Json is None or RealDictCursor is None:
            raise RuntimeError("psycopg2 is required for PostgresTableStoreV2")
        super().__init__(engine=engine)
        self.dsn = dsn
        self.connect_kwargs = deepcopy(connect_kwargs or {})
        self._init_db()

    def save_initial_table(
        self,
        table_id: str,
        table: dict[str, Any],
        *,
        owner_key: str | None = None,
        source: dict[str, Any] | None = None,
        overwrite: bool = True,
    ) -> None:
        with self._connect() as conn:
            self._insert_initial(conn, table_id, table, owner_key=owner_key, source=source, overwrite=overwrite)

    def create_batch(self, records: list[dict[str, Any]]) -> None:
        with self._connect() as conn:
            for record in records:
                if not self._insert_initial(conn, **record, overwrite=False):
                    raise ValueError("Duplicate table ID")

    def replace_source(self, table_id: str, expected: dict, source: dict) -> bool:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE tables SET source_json = %s WHERE table_id = %s AND source_json::jsonb = %s::jsonb",
                    (Json(source), table_id, Json(expected)),
                )
                return cur.rowcount == 1

    def _insert_initial(
        self, conn,
        table_id: str,
        table: dict[str, Any],
        *,
        owner_key: str | None = None,
        source: dict[str, Any] | None = None,
        overwrite: bool = True,
    ) -> bool:
        on_conflict = "DO NOTHING"
        if overwrite:
            on_conflict = """DO UPDATE SET
                owner_key = EXCLUDED.owner_key,
                source_json = EXCLUDED.source_json,
                current_version = EXCLUDED.current_version,
                initial_snapshot_json = EXCLUDED.initial_snapshot_json,
                current_snapshot_json = EXCLUDED.current_snapshot_json,
                updated_at = NOW()"""
        with conn.cursor() as cur:
            if overwrite:
                cur.execute("SELECT table_id FROM tables WHERE table_id = %s FOR UPDATE", (table_id,))
                cur.execute("DELETE FROM table_row_chunks WHERE table_id = %s", (table_id,))
                cur.execute("DELETE FROM table_tx_log WHERE table_id = %s", (table_id,))
                cur.execute("DELETE FROM table_snapshots WHERE table_id = %s", (table_id,))
            cur.execute(
                f"""
                INSERT INTO tables (
                    table_id,
                    owner_key,
                    source_json,
                    current_version,
                    initial_snapshot_json,
                    current_snapshot_json,
                    created_at,
                    updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, NOW(), NOW())
                ON CONFLICT (table_id) {on_conflict}
                """,
                (
                    table_id,
                    owner_key or "",
                    Json(source or {}),
                    int(table.get("version", 1)),
                    Json(table),
                    Json(table),
                ),
            )
            if not cur.rowcount:
                return False
            cur.execute(
                """
                INSERT INTO table_snapshots (
                    table_id,
                    version,
                    snapshot_json,
                    kind,
                    created_at
                )
                VALUES (%s, %s, %s, %s, NOW())
                """,
                (table_id, int(table.get("version", 1)), Json(table), "initial"),
            )
        return True

    def read_row_slice(self, table_id: str, start: int, count: int):
        with self._connect() as conn:
            if conn.server_version < 120000:
                return None
            conn.set_session(isolation_level="REPEATABLE READ")
            return self._read_slice(conn, table_id, start, count)

    def apply_row_slice(self, table_id: str, tx: Transaction, row_index: int) -> EngineResult:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT table_id FROM tables WHERE table_id = %s FOR UPDATE", (table_id,))
            table = self._read_slice(conn, table_id, max(0, row_index), 1)
            return apply_locked_row(self, conn, table_id, tx, row_index, table)

    @staticmethod
    def _overlay(cur, table_id, table, start=0):
        if not table.get("rows"):
            return table
        cur.execute("""
            SELECT row_index, row_json FROM table_row_chunks
            WHERE table_id = %s AND row_index >= %s AND row_index < %s
        """, (table_id, start, start + len(table["rows"])))
        return merge_rows(table, start, ((c["row_index"], c["row_json"]) for c in cur))

    def _read_slice(self, conn, table_id, start, count):
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT current_version, n, doc->'meta' AS meta, doc->'columns' AS cols,
                       doc->'columnOrder' AS ordering,
                       CASE WHEN n > 0 AND %s > 0 THEN jsonb_path_query_array(
                           doc, '$.rows[$first to $last]',
                           jsonb_build_object('first', least(%s, n-1), 'last', least(%s, n-1)))
                       ELSE '[]'::jsonb END AS selected
                FROM (SELECT current_version, current_snapshot_json AS doc,
                             jsonb_array_length(current_snapshot_json->'rows') AS n
                      FROM tables WHERE table_id = %s) AS snapshot
            """, (count, start, start + count - 1, table_id))
            row = cur.fetchone()
            if not row:
                return None
            return self._overlay(cur, table_id, {
                "version": row["current_version"], "rowCount": row["n"] or 0,
                "meta": row["meta"] or {}, "columns": row["cols"] or [],
                "columnOrder": row["ordering"] or [], "rows": row["selected"],
            }, min(start, max(0, row["n"] - 1)))

    def get_table(self, table_id: str) -> dict[str, Any] | None:
        row = self._fetch_table_row(table_id)
        if row is None:
            return None
        return deepcopy(row["current_snapshot_json"])

    def get_state(self, table_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            conn.set_session(isolation_level="REPEATABLE READ")
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM tables WHERE table_id = %s", (table_id,))
                row = self._materialize(cur, cur.fetchone())
            if row is None:
                return None
            history = self._get_history_with_conn(table_id, conn)
        return {
            "tableId": row["table_id"],
            "createdAt": _to_iso(row["created_at"]),
            "updatedAt": _to_iso(row["updated_at"]),
            "ownerKey": row["owner_key"] or "",
            "source": deepcopy(row["source_json"] or {}),
            "initialTable": deepcopy(row["initial_snapshot_json"]),
            "table": deepcopy(row["current_snapshot_json"]),
            "version": int(row["current_version"]),
            "history": history,
        }

    def delete_table(self, table_id: str) -> bool:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM tables WHERE table_id = %s", (table_id,))
                changed = cur.rowcount
        return changed > 0

    def get_table_metadata(self, table_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT table_id, created_at, updated_at, owner_key, source_json, current_version
                    FROM tables
                    WHERE table_id = %s
                    """,
                    (table_id,),
                )
                row = cur.fetchone()
        if row is None:
            return None
        return {
            "tableId": row["table_id"],
            "createdAt": _to_iso(row["created_at"]),
            "updatedAt": _to_iso(row["updated_at"]),
            "ownerKey": row["owner_key"] or "",
            "source": deepcopy(row["source_json"] or {}),
            "version": int(row["current_version"]),
        }

    def list_table_states(self, *, limit: int = 100) -> list[dict[str, Any]]:
        bounded_limit = max(0, min(int(limit), 500))
        with self._connect() as conn:
            conn.set_session(isolation_level="REPEATABLE READ")
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT *
                    FROM tables
                    ORDER BY updated_at DESC
                    LIMIT %s
                    """,
                    (bounded_limit,),
                )
                rows = cur.fetchall()
                rows = [self._materialize(cur, row) for row in rows]
        result: list[dict[str, Any]] = []
        for row in rows:
            result.append(
                {
                    "tableId": row["table_id"],
                    "createdAt": _to_iso(row["created_at"]),
                    "updatedAt": _to_iso(row["updated_at"]),
                    "ownerKey": row["owner_key"] or "",
                    "source": deepcopy(row["source_json"] or {}),
                    "initialTable": deepcopy(row["initial_snapshot_json"]),
                    "table": deepcopy(row["current_snapshot_json"]),
                    "version": int(row["current_version"]),
                    "history": [],
                }
            )
        return result

    def list_table_metadata(self, *, limit: int = 100, offset: int = 0, workspace_id: str | None = None) -> list[dict[str, Any]]:
        bounded_limit = max(0, min(int(limit), 500))
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        table_id,
                        created_at,
                        updated_at,
                        owner_key,
                        source_json,
                        current_version,
                        COALESCE(current_snapshot_json -> 'meta' ->> 'name', table_id) AS table_name,
                        COALESCE(current_snapshot_json -> 'meta' ->> 'description', '') AS table_description,
                        jsonb_array_length(COALESCE(current_snapshot_json -> 'rows', '[]'::jsonb)) AS row_count,
                        jsonb_array_length(COALESCE(current_snapshot_json -> 'columns', '[]'::jsonb)) AS column_count
                    FROM tables
                    WHERE (%s IS NULL OR source_json ->> 'workspaceId' = %s)
                    ORDER BY updated_at DESC, table_id DESC
                    LIMIT %s OFFSET %s
                    """,
                    (workspace_id, workspace_id, bounded_limit, max(0, offset)),
                )
                rows = cur.fetchall()
        return [
            {
                "tableId": row["table_id"],
                "createdAt": _to_iso(row["created_at"]),
                "updatedAt": _to_iso(row["updated_at"]),
                "ownerKey": row["owner_key"] or "",
                "source": deepcopy(row["source_json"] or {}),
                "version": int(row["current_version"]),
                "name": str(row["table_name"] or row["table_id"]),
                "description": str(row["table_description"] or ""),
                "rowCount": int(row["row_count"] or 0),
                "columnCount": int(row["column_count"] or 0),
            }
            for row in rows
        ]

    def get_history(self, table_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return self._get_history_with_conn(table_id, conn)

    def get_history_since_version(
        self,
        table_id: str,
        base_version: int,
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return self._get_history_since_version_with_conn(
                table_id,
                base_version,
                conn,
            )

    def get_latest_history(self, table_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT applied_tx_json
                    FROM table_tx_log
                    WHERE table_id = %s
                    ORDER BY seq DESC
                    LIMIT 1
                    """,
                    (table_id,),
                )
                row = cur.fetchone()
        return deepcopy(row["applied_tx_json"]) if row is not None else None

    def transfer_ownership(
        self,
        *,
        current_owner_key: str,
        new_owner_key: str,
        current_workspace_id: str,
        new_workspace_id: str,
    ) -> list[str]:
        transferred: list[str] = []
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT table_id, source_json
                    FROM tables
                    WHERE owner_key = %s
                    FOR UPDATE
                    """,
                    (current_owner_key,),
                )
                for row in cur.fetchall():
                    source = deepcopy(row["source_json"] or {})
                    if source.get("workspaceId") != current_workspace_id:
                        continue
                    acl = deepcopy(source.get("acl") or {})
                    acl["owner"] = new_owner_key
                    acl["viewers"] = [
                        item
                        for item in acl.get("viewers", [])
                        if item != current_owner_key
                    ]
                    acl["editors"] = [
                        item
                        for item in acl.get("editors", [])
                        if item != current_owner_key
                    ]
                    source["workspaceId"] = new_workspace_id
                    source["acl"] = acl
                    cur.execute(
                        """
                        UPDATE tables
                        SET owner_key = %s, source_json = %s, updated_at = NOW()
                        WHERE table_id = %s
                        """,
                        (new_owner_key, Json(source), row["table_id"]),
                    )
                    transferred.append(row["table_id"])
        return transferred

    def replay_table(self, table_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            conn.set_session(isolation_level="REPEATABLE READ")
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT initial_snapshot_json FROM tables WHERE table_id = %s", (table_id,))
                table_row = cur.fetchone()
                if table_row is None:
                    return None
                cur.execute(
                    """
                    SELECT version, snapshot_json
                    FROM table_snapshots
                    WHERE table_id = %s
                    ORDER BY version DESC, id DESC
                    LIMIT 1
                    """,
                    (table_id,),
                )
                snapshot_row = cur.fetchone()
                if snapshot_row is None:
                    start_table = deepcopy(table_row["initial_snapshot_json"])
                    start_version = int(start_table.get("version", 1))
                else:
                    start_table = deepcopy(snapshot_row["snapshot_json"])
                    start_version = int(snapshot_row["version"])

                cur.execute(
                    """
                    SELECT applied_tx_json
                    FROM table_tx_log
                    WHERE table_id = %s AND applied_version > %s
                    ORDER BY seq ASC
                    """,
                    (table_id, start_version),
                )
                rows = cur.fetchall()

        initial_document = TableDocument.from_dict(start_table)
        applied_history = [AppliedTx.from_dict(row["applied_tx_json"]) for row in rows]
        replayed = self.engine.apply_history(initial_document, applied_history)
        return replayed.to_dict()

    def apply_transaction(
        self,
        table_id: str,
        tx: Transaction | dict[str, Any],
    ) -> EngineResult:
        if isinstance(tx, dict):
            tx = Transaction.from_dict(tx)

        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT * FROM tables WHERE table_id = %s FOR UPDATE",
                    (table_id,),
                )
                table_row = self._materialize(cur, cur.fetchone())
                if table_row is None:
                    return EngineResult(
                        ok=False,
                        error={"type": "error", "message": f"table not found: {table_id}"},
                    )

                table = deepcopy(table_row["current_snapshot_json"])
                document = TableDocument.from_dict(table)
                matching_history = self._get_transaction_history_with_conn(
                    table_id,
                    tx.id,
                    conn,
                )
                idempotent_result = self._find_idempotent_transaction_result(
                    matching_history,
                    document,
                    tx,
                )
                if idempotent_result is not None:
                    return idempotent_result
                conflicting_history = (
                    self._get_history_since_version_with_conn(table_id, tx.base_version, conn)
                    if tx.base_version < document.version
                    else []
                )
                version_conflict = self._build_version_conflict_error(
                    conflicting_history,
                    document,
                    tx,
                )
                if version_conflict is not None:
                    return EngineResult(ok=False, error=version_conflict)

                result = self.engine.apply_transaction(document, tx)
                if not result.ok or result.document is None or result.applied_tx is None:
                    return result

                self._persist_success(conn, table_id, result.document.to_dict(), result.applied_tx)
                return result

    def undo_last(self, table_id: str, *, tx_id: str | None = None) -> EngineResult:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT * FROM tables WHERE table_id = %s FOR UPDATE",
                    (table_id,),
                )
                table_row = self._materialize(cur, cur.fetchone())
                if table_row is None:
                    return EngineResult(
                        ok=False,
                        error={"type": "error", "message": f"table not found: {table_id}"},
                    )

                cur.execute(
                    """
                    SELECT applied_tx_json
                    FROM table_tx_log
                    WHERE table_id = %s
                    ORDER BY seq DESC
                    LIMIT 1
                    """,
                    (table_id,),
                )
                last_row = cur.fetchone()
                if last_row is None:
                    return EngineResult(
                        ok=False,
                        error={"type": "error", "message": "no history to undo"},
                    )

                last_applied_tx = AppliedTx.from_dict(last_row["applied_tx_json"])
                current_table = TableDocument.from_dict(table_row["current_snapshot_json"])
                reverse_tx = self.engine.generate_reverse_transaction(
                    last_applied_tx,
                    base_version=current_table.version,
                    tx_id=tx_id,
                )
                result = self.engine.apply_transaction(current_table, reverse_tx)
                if not result.ok or result.document is None or result.applied_tx is None:
                    return result

                self._persist_success(conn, table_id, result.document.to_dict(), result.applied_tx)
                return result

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
                    CREATE TABLE IF NOT EXISTS tables (
                        table_id TEXT PRIMARY KEY,
                        owner_key TEXT NOT NULL DEFAULT '',
                        source_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                        current_version INTEGER NOT NULL,
                        initial_snapshot_json JSONB NOT NULL,
                        current_snapshot_json JSONB NOT NULL,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS table_row_chunks (
                        table_id TEXT NOT NULL REFERENCES tables(table_id) ON DELETE CASCADE,
                        row_index INTEGER NOT NULL,
                        row_json JSONB NOT NULL,
                        PRIMARY KEY (table_id, row_index)
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS table_tx_log (
                        seq BIGSERIAL PRIMARY KEY,
                        tx_id TEXT NOT NULL,
                        table_id TEXT NOT NULL REFERENCES tables(table_id) ON DELETE CASCADE,
                        base_version INTEGER NOT NULL,
                        applied_version INTEGER NOT NULL,
                        tx_json JSONB NOT NULL,
                        applied_tx_json JSONB NOT NULL,
                        write_set TEXT[] NOT NULL DEFAULT '{}'::text[],
                        read_set TEXT[] NOT NULL DEFAULT '{}'::text[],
                        meta_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_table_tx_log_table_seq
                    ON table_tx_log(table_id, seq)
                    """
                )
                cur.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_table_tx_log_table_version
                    ON table_tx_log(table_id, applied_version)
                    """
                )
                cur.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_table_tx_log_table_tx_id
                    ON table_tx_log(table_id, tx_id)
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS table_snapshots (
                        id BIGSERIAL PRIMARY KEY,
                        table_id TEXT NOT NULL REFERENCES tables(table_id) ON DELETE CASCADE,
                        version INTEGER NOT NULL,
                        snapshot_json JSONB NOT NULL,
                        kind TEXT NOT NULL DEFAULT 'periodic',
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_table_snapshots_table_version
                    ON table_snapshots(table_id, version)
                    """
                )

    def _materialize(self, cur, row):
        if row is not None:
            table = row["current_snapshot_json"]
            if table.get("version", 1) != row["current_version"]:
                table["version"] = row["current_version"]
                self._overlay(cur, row["table_id"], table)
                row["current_snapshot_json"] = TableDocument.from_dict(table).to_dict()
        return row

    def _fetch_table_row(self, table_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            conn.set_session(isolation_level="REPEATABLE READ")
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM tables WHERE table_id = %s", (table_id,))
                return self._materialize(cur, cur.fetchone())

    def compact_row_chunks(self, table_id: str) -> bool:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                return self._compact(cur, table_id) is not None

    def _compact(self, cur, table_id):
        cur.execute("SELECT * FROM tables WHERE table_id = %s FOR UPDATE", (table_id,))
        row = self._materialize(cur, cur.fetchone())
        if row is None:
            return None
        table = row["current_snapshot_json"]
        cur.execute("UPDATE tables SET current_snapshot_json = %s WHERE table_id = %s", (Json(table), table_id))
        cur.execute("DELETE FROM table_row_chunks WHERE table_id = %s", (table_id,))
        return table

    def _get_history_with_conn(
        self,
        table_id: str,
        conn: Any,
    ) -> list[dict[str, Any]]:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT applied_tx_json
                FROM table_tx_log
                WHERE table_id = %s
                ORDER BY seq ASC
                """,
                (table_id,),
            )
            rows = cur.fetchall()
        return [deepcopy(row["applied_tx_json"]) for row in rows]

    def _get_transaction_history_with_conn(
        self,
        table_id: str,
        tx_id: str,
        conn: Any,
    ) -> list[dict[str, Any]]:
        if not tx_id:
            return []
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT applied_tx_json
                FROM table_tx_log
                WHERE table_id = %s AND tx_id = %s
                ORDER BY seq ASC
                LIMIT 1
                """,
                (table_id, tx_id),
            )
            row = cur.fetchone()
        return [deepcopy(row["applied_tx_json"])] if row is not None else []

    def _get_history_since_version_with_conn(
        self,
        table_id: str,
        base_version: int,
        conn: Any,
    ) -> list[dict[str, Any]]:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT applied_tx_json
                FROM table_tx_log
                WHERE table_id = %s AND applied_version > %s
                ORDER BY seq ASC
                """,
                (table_id, base_version),
            )
            rows = cur.fetchall()
        return [deepcopy(row["applied_tx_json"]) for row in rows]

    def _persist_success(
        self,
        conn: Any,
        table_id: str,
        table: dict[str, Any],
        applied_tx: AppliedTx,
        *, row_index: int | None = None,
    ) -> None:
        version = int(table.get("version", 1))
        applied_dict = applied_tx.to_dict()
        tx_dict = applied_tx.original_tx.to_dict()

        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            if row_index is None:
                cur.execute("DELETE FROM table_row_chunks WHERE table_id = %s", (table_id,))
                cur.execute(
                    """
                    UPDATE tables
                    SET current_version = %s,
                        current_snapshot_json = %s,
                        updated_at = NOW()
                    WHERE table_id = %s
                    """,
                    (version, Json(table), table_id),
                )
            else:
                cur.execute("""
                    INSERT INTO table_row_chunks (table_id, row_index, row_json) VALUES (%s, %s, %s)
                    ON CONFLICT(table_id, row_index) DO UPDATE SET row_json = excluded.row_json
                """, (table_id, row_index, Json(table["rows"][0])))
                cur.execute("UPDATE tables SET current_version = %s, updated_at = NOW() WHERE table_id = %s",
                            (version, table_id))
            cur.execute(
                """
                INSERT INTO table_tx_log (
                    tx_id,
                    table_id,
                    base_version,
                    applied_version,
                    tx_json,
                    applied_tx_json,
                    write_set,
                    read_set,
                    meta_json,
                    created_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                """,
                (
                    applied_tx.id,
                    table_id,
                    applied_tx.original_tx.base_version,
                    version,
                    Json(tx_dict),
                    Json(applied_dict),
                    applied_tx.original_tx.write_set,
                    applied_tx.original_tx.read_set,
                    Json(applied_tx.meta.to_dict()),
                ),
            )
            cur.execute(
                "SELECT COUNT(*) AS count FROM table_tx_log WHERE table_id = %s",
                (table_id,),
            )
            tx_count_row = cur.fetchone()
            tx_count = int(tx_count_row["count"]) if tx_count_row else 0
            if tx_count % SNAPSHOT_INTERVAL == 0:
                if row_index is not None:
                    table = self._compact(cur, table_id)
                cur.execute(
                    """
                    INSERT INTO table_snapshots (
                        table_id,
                        version,
                        snapshot_json,
                        kind,
                        created_at
                    )
                    VALUES (%s, %s, %s, %s, NOW())
                    """,
                    (table_id, version, Json(table), "periodic"),
                )
