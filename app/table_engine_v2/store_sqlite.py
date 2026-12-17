from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from app.table_engine import TableDocument
from app.table_engine_v2.row_chunks import apply_locked_row, merge_rows
from app.table_engine_v2.engine import TableEngineV2
from app.table_engine_v2.store_base import (
    DEFAULT_SQLITE_DB_PATH,
    SNAPSHOT_INTERVAL,
    TableStoreV2,
    _json_dumps,
    _json_loads,
    _now_iso,
)
from app.table_engine_v2.tx import AppliedTx, EngineResult, Transaction


class SqliteTableStoreV2(TableStoreV2):
    """最小持久化版本：当前快照 + append-only tx log + periodic snapshots。"""

    def __init__(
        self,
        db_path: str | Path | None = None,
        engine: TableEngineV2 | None = None,
    ):
        super().__init__(engine=engine)
        self.db_path = Path(db_path or DEFAULT_SQLITE_DB_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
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
            conn.execute("BEGIN IMMEDIATE")
            self._insert_initial(conn, table_id, table, owner_key=owner_key, source=source, overwrite=overwrite)

    def create_batch(self, records: list[dict[str, Any]]) -> None:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            for record in records:
                if not self._insert_initial(conn, **record, overwrite=False):
                    raise ValueError("Duplicate table ID")

    def replace_source(self, table_id: str, expected: dict, source: dict) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE tables SET source_json = ? WHERE table_id = ? AND source_json = ?",
                (_json_dumps(source), table_id, _json_dumps(expected)),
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
        now = _now_iso()
        table_json = _json_dumps(table)
        source_json = _json_dumps(source or {})
        version = int(table.get("version", 1))

        if not overwrite and conn.execute("SELECT 1 FROM tables WHERE table_id = ?", (table_id,)).fetchone():
            return False
        conn.execute("DELETE FROM table_row_chunks WHERE table_id = ?", (table_id,))
        conn.execute("DELETE FROM table_tx_log WHERE table_id = ?", (table_id,))
        conn.execute("DELETE FROM table_snapshots WHERE table_id = ?", (table_id,))
        conn.execute(
            """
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
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(table_id) DO UPDATE SET
                owner_key = excluded.owner_key,
                source_json = excluded.source_json,
                current_version = excluded.current_version,
                initial_snapshot_json = excluded.initial_snapshot_json,
                current_snapshot_json = excluded.current_snapshot_json,
                updated_at = excluded.updated_at
            """,
            (
                table_id,
                owner_key or "",
                source_json,
                version,
                table_json,
                table_json,
                now,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO table_snapshots (
                table_id,
                version,
                snapshot_json,
                kind,
                created_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (table_id, version, table_json, "initial", now),
        )
        return True

    def read_row_slice(self, table_id: str, start: int, count: int):
        with self._connect() as conn:
            conn.execute("BEGIN")
            return self._read_slice(conn, table_id, start, count)

    def apply_row_slice(self, table_id: str, tx: Transaction, row_index: int) -> EngineResult:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            table = self._read_slice(conn, table_id, max(0, row_index), 1)
            return apply_locked_row(self, conn, table_id, tx, row_index, table)

    @staticmethod
    def _overlay(conn, table_id, table, start=0):
        if not table.get("rows"):
            return table
        chunks = conn.execute("""
            SELECT row_index, row_json FROM table_row_chunks
            WHERE table_id = ? AND row_index >= ? AND row_index < ?
        """, (table_id, start, start + len(table["rows"])))
        return merge_rows(table, start, ((i, _json_loads(data, {})) for i, data in chunks))

    def _read_slice(self, conn, table_id, start, count):
        row = conn.execute("""
            SELECT current_version, json_array_length(current_snapshot_json, '$.rows') AS n,
                   json_extract(current_snapshot_json, '$.meta') AS meta,
                   json_extract(current_snapshot_json, '$.columns') AS columns_json,
                   json_extract(current_snapshot_json, '$.columnOrder') AS ordering
            FROM tables WHERE table_id = ?
        """, (table_id,)).fetchone()
        if row is None:
            return None
        total = row["n"] or 0
        offset = min(start, max(0, total - 1))
        rows = conn.execute("""
            SELECT item.value FROM tables AS t, json_each(t.current_snapshot_json, '$.rows') AS item
            WHERE t.table_id = ? LIMIT ? OFFSET ?
        """, (table_id, count, offset)) if count else []
        return self._overlay(conn, table_id, {
            "version": row["current_version"], "rowCount": total,
            "meta": _json_loads(row["meta"], {}), "columns": _json_loads(row["columns_json"], []),
            "columnOrder": _json_loads(row["ordering"], []),
            "rows": [_json_loads(item["value"], {}) for item in rows],
        }, offset)

    def get_table(self, table_id: str) -> dict[str, Any] | None:
        row = self._fetch_table_row(table_id)
        if row is None:
            return None
        return row["document"]

    def get_state(self, table_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            conn.execute("BEGIN")
            row = self._fetch_table_row(table_id, conn=conn)
            if row is None:
                return None
            history = self._get_history_with_conn(table_id, conn)
        return {
            "tableId": row["table_id"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
            "ownerKey": row["owner_key"] or "",
            "source": _json_loads(row["source_json"], {}),
            "initialTable": _json_loads(row["initial_snapshot_json"], {}),
            "table": row["document"],
            "version": row["current_version"],
            "history": history,
        }

    def delete_table(self, table_id: str) -> bool:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            exists = conn.execute(
                "SELECT 1 FROM tables WHERE table_id = ?",
                (table_id,),
            ).fetchone()
            if exists is None:
                return False
            conn.execute("DELETE FROM table_tx_log WHERE table_id = ?", (table_id,))
            conn.execute("DELETE FROM table_snapshots WHERE table_id = ?", (table_id,))
            conn.execute("DELETE FROM table_row_chunks WHERE table_id = ?", (table_id,))
            conn.execute("DELETE FROM tables WHERE table_id = ?", (table_id,))
        return True

    def get_table_metadata(self, table_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT table_id, created_at, updated_at, owner_key, source_json, current_version
                FROM tables
                WHERE table_id = ?
                """,
                (table_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "tableId": row["table_id"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
            "ownerKey": row["owner_key"] or "",
            "source": _json_loads(row["source_json"], {}),
            "version": int(row["current_version"]),
        }

    def list_table_states(self, *, limit: int = 100) -> list[dict[str, Any]]:
        bounded_limit = max(0, min(int(limit), 500))
        with self._connect() as conn:
            conn.execute("BEGIN")
            rows = conn.execute(
                """
                SELECT *
                FROM tables
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (bounded_limit,),
            ).fetchall()
            rows = [self._materialize(conn, row) for row in rows]
        result: list[dict[str, Any]] = []
        for row in rows:
            result.append(
                {
                    "tableId": row["table_id"],
                    "createdAt": row["created_at"],
                    "updatedAt": row["updated_at"],
                    "ownerKey": row["owner_key"] or "",
                    "source": _json_loads(row["source_json"], {}),
                    "initialTable": _json_loads(row["initial_snapshot_json"], {}),
                    "table": row["document"],
                    "version": row["current_version"],
                    "history": [],
                }
            )
        return result

    def list_table_metadata(self, *, limit: int = 100, offset: int = 0, workspace_id: str | None = None) -> list[dict[str, Any]]:
        bounded_limit = max(0, min(int(limit), 500))
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    table_id,
                    created_at,
                    updated_at,
                    owner_key,
                    source_json,
                    current_version,
                    COALESCE(json_extract(current_snapshot_json, '$.meta.name'), table_id) AS table_name,
                    COALESCE(json_extract(current_snapshot_json, '$.meta.description'), '') AS table_description,
                    COALESCE(json_array_length(current_snapshot_json, '$.rows'), 0) AS row_count,
                    COALESCE(json_array_length(current_snapshot_json, '$.columns'), 0) AS column_count
                FROM tables
                WHERE (? IS NULL OR json_extract(source_json, '$.workspaceId') = ?)
                    ORDER BY updated_at DESC, table_id DESC
                LIMIT ? OFFSET ?
                """,
                (workspace_id, workspace_id, bounded_limit, max(0, offset)),
            ).fetchall()
        return [
            {
                "tableId": row["table_id"],
                "createdAt": row["created_at"],
                "updatedAt": row["updated_at"],
                "ownerKey": row["owner_key"] or "",
                "source": _json_loads(row["source_json"], {}),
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
            rows = conn.execute(
                """
                SELECT applied_tx_json
                FROM table_tx_log
                WHERE table_id = ?
                ORDER BY seq ASC
                """,
                (table_id,),
            ).fetchall()
        return [_json_loads(row["applied_tx_json"], {}) for row in rows]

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
            row = conn.execute(
                """
                SELECT applied_tx_json
                FROM table_tx_log
                WHERE table_id = ?
                ORDER BY seq DESC
                LIMIT 1
                """,
                (table_id,),
            ).fetchone()
        return _json_loads(row["applied_tx_json"], {}) if row is not None else None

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
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                "SELECT table_id, source_json FROM tables WHERE owner_key = ?",
                (current_owner_key,),
            ).fetchall()
            for row in rows:
                source = _json_loads(row["source_json"], {})
                if source.get("workspaceId") != current_workspace_id:
                    continue
                acl = dict(source.get("acl") or {})
                acl["owner"] = new_owner_key
                acl["viewers"] = [
                    item for item in acl.get("viewers", []) if item != current_owner_key
                ]
                acl["editors"] = [
                    item for item in acl.get("editors", []) if item != current_owner_key
                ]
                source["workspaceId"] = new_workspace_id
                source["acl"] = acl
                conn.execute(
                    """
                    UPDATE tables
                    SET owner_key = ?, source_json = ?, updated_at = ?
                    WHERE table_id = ?
                    """,
                    (
                        new_owner_key,
                        _json_dumps(source),
                        _now_iso(),
                        row["table_id"],
                    ),
                )
                transferred.append(row["table_id"])
        return transferred

    def replay_table(self, table_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            conn.execute("BEGIN")
            snapshot_row = conn.execute(
                """
                SELECT version, snapshot_json
                FROM table_snapshots
                WHERE table_id = ?
                ORDER BY version DESC, id DESC
                LIMIT 1
                """,
                (table_id,),
            ).fetchone()
            if snapshot_row is None:
                return None

            history_rows = conn.execute(
                """
                SELECT applied_tx_json
                FROM table_tx_log
                WHERE table_id = ? AND applied_version > ?
                ORDER BY seq ASC
                """,
                (table_id, snapshot_row["version"]),
            ).fetchall()

        snapshot_table = _json_loads(snapshot_row["snapshot_json"], {})
        initial_document = TableDocument.from_dict(snapshot_table)
        applied_history = [
            AppliedTx.from_dict(_json_loads(history_row["applied_tx_json"], {}))
            for history_row in history_rows
        ]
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
            conn.execute("BEGIN IMMEDIATE")
            table_row = self._fetch_table_row(table_id, conn=conn)
            if table_row is None:
                return EngineResult(
                    ok=False,
                    error={"type": "error", "message": f"表格不存在: {table_id}"},
                )

            table = table_row["document"]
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
            conn.execute("BEGIN IMMEDIATE")
            table_row = self._fetch_table_row(table_id, conn=conn)
            if table_row is None:
                return EngineResult(
                    ok=False,
                    error={"type": "error", "message": f"表格不存在: {table_id}"},
                )

            last_row = conn.execute(
                """
                SELECT applied_tx_json
                FROM table_tx_log
                WHERE table_id = ?
                ORDER BY seq DESC
                LIMIT 1
                """,
                (table_id,),
            ).fetchone()
            if last_row is None:
                return EngineResult(
                    ok=False,
                    error={"type": "error", "message": "没有可撤销的历史"},
                )

            last_applied_tx = AppliedTx.from_dict(_json_loads(last_row["applied_tx_json"], {}))
            current_table = TableDocument.from_dict(table_row["document"])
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
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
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
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS tables (
                    table_id TEXT PRIMARY KEY,
                    owner_key TEXT NOT NULL DEFAULT '',
                    source_json TEXT NOT NULL DEFAULT '{}',
                    current_version INTEGER NOT NULL,
                    initial_snapshot_json TEXT NOT NULL,
                    current_snapshot_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS table_row_chunks (
                    table_id TEXT NOT NULL REFERENCES tables(table_id) ON DELETE CASCADE,
                    row_index INTEGER NOT NULL,
                    row_json TEXT NOT NULL,
                    PRIMARY KEY (table_id, row_index)
                );
                CREATE TABLE IF NOT EXISTS table_tx_log (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    tx_id TEXT NOT NULL,
                    table_id TEXT NOT NULL,
                    base_version INTEGER NOT NULL,
                    applied_version INTEGER NOT NULL,
                    tx_json TEXT NOT NULL,
                    applied_tx_json TEXT NOT NULL,
                    write_set_json TEXT NOT NULL DEFAULT '[]',
                    read_set_json TEXT NOT NULL DEFAULT '[]',
                    meta_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_table_tx_log_table_seq
                ON table_tx_log(table_id, seq);

                CREATE INDEX IF NOT EXISTS idx_table_tx_log_table_version
                ON table_tx_log(table_id, applied_version);

                CREATE INDEX IF NOT EXISTS idx_table_tx_log_table_tx_id
                ON table_tx_log(table_id, tx_id);

                CREATE TABLE IF NOT EXISTS table_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    table_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT 'periodic',
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_table_snapshots_table_version
                ON table_snapshots(table_id, version);
                """
            )

    def _materialize(self, conn, row):
        if row is None:
            return None
        table = _json_loads(row["current_snapshot_json"], {})
        if table.get("version", 1) != row["current_version"]:
            table["version"] = row["current_version"]
            self._overlay(conn, row["table_id"], table)
            # Preserve the same optional-field defaults produced by full engine writes.
            table = TableDocument.from_dict(table).to_dict()
        return dict(row, document=table)

    def _fetch_table_row(self, table_id: str, *, conn=None):
        if conn is None:
            with self._connect() as owned:
                owned.execute("BEGIN")
                return self._fetch_table_row(table_id, conn=owned)
        row = conn.execute("SELECT * FROM tables WHERE table_id = ?", (table_id,)).fetchone()
        return self._materialize(conn, row)

    def compact_row_chunks(self, table_id: str) -> bool:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            return self._compact(conn, table_id) is not None

    def _compact(self, conn, table_id):
        row = self._fetch_table_row(table_id, conn=conn)
        if row is None:
            return None
        table_json = _json_dumps(row["document"])
        conn.execute("UPDATE tables SET current_snapshot_json = ? WHERE table_id = ?", (table_json, table_id))
        conn.execute("DELETE FROM table_row_chunks WHERE table_id = ?", (table_id,))
        return table_json

    def _get_history_with_conn(
        self,
        table_id: str,
        conn: sqlite3.Connection,
    ) -> list[dict[str, Any]]:
        rows = conn.execute(
            """
            SELECT applied_tx_json
            FROM table_tx_log
            WHERE table_id = ?
            ORDER BY seq ASC
            """,
            (table_id,),
        ).fetchall()
        return [_json_loads(row["applied_tx_json"], {}) for row in rows]

    def _get_transaction_history_with_conn(
        self,
        table_id: str,
        tx_id: str,
        conn: sqlite3.Connection,
    ) -> list[dict[str, Any]]:
        if not tx_id:
            return []
        row = conn.execute(
            """
            SELECT applied_tx_json
            FROM table_tx_log
            WHERE table_id = ? AND tx_id = ?
            ORDER BY seq ASC
            LIMIT 1
            """,
            (table_id, tx_id),
        ).fetchone()
        return [_json_loads(row["applied_tx_json"], {})] if row is not None else []

    def _get_history_since_version_with_conn(
        self,
        table_id: str,
        base_version: int,
        conn: sqlite3.Connection,
    ) -> list[dict[str, Any]]:
        rows = conn.execute(
            """
            SELECT applied_tx_json
            FROM table_tx_log
            WHERE table_id = ? AND applied_version > ?
            ORDER BY seq ASC
            """,
            (table_id, base_version),
        ).fetchall()
        return [_json_loads(row["applied_tx_json"], {}) for row in rows]

    def _persist_success(
        self,
        conn: sqlite3.Connection,
        table_id: str,
        table: dict[str, Any],
        applied_tx: AppliedTx,
        *, row_index: int | None = None,
    ) -> None:
        now = _now_iso()
        version = int(table.get("version", 1))
        applied_dict = applied_tx.to_dict()
        tx_dict = applied_tx.original_tx.to_dict()

        if row_index is None:
            conn.execute("DELETE FROM table_row_chunks WHERE table_id = ?", (table_id,))
            table_json = _json_dumps(table)
            conn.execute(
                """
                UPDATE tables
                SET current_version = ?,
                    current_snapshot_json = ?,
                    updated_at = ?
                WHERE table_id = ?
                """,
                (version, table_json, now, table_id),
            )
        else:
            conn.execute("""
                INSERT INTO table_row_chunks (table_id, row_index, row_json) VALUES (?, ?, ?)
                ON CONFLICT(table_id, row_index) DO UPDATE SET row_json = excluded.row_json
            """, (table_id, row_index, _json_dumps(table["rows"][0])))
            conn.execute("UPDATE tables SET current_version = ?, updated_at = ? WHERE table_id = ?",
                         (version, now, table_id))
        conn.execute(
            """
            INSERT INTO table_tx_log (
                tx_id,
                table_id,
                base_version,
                applied_version,
                tx_json,
                applied_tx_json,
                write_set_json,
                read_set_json,
                meta_json,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                applied_tx.id,
                table_id,
                applied_tx.original_tx.base_version,
                version,
                _json_dumps(tx_dict),
                _json_dumps(applied_dict),
                _json_dumps(applied_tx.original_tx.write_set),
                _json_dumps(applied_tx.original_tx.read_set),
                _json_dumps(applied_tx.meta.to_dict()),
                now,
            ),
        )

        tx_count_row = conn.execute(
            "SELECT COUNT(*) AS count FROM table_tx_log WHERE table_id = ?",
            (table_id,),
        ).fetchone()
        tx_count = int(tx_count_row["count"]) if tx_count_row else 0
        if tx_count % SNAPSHOT_INTERVAL == 0:
            if row_index is not None:
                table_json = self._compact(conn, table_id)
            conn.execute(
                """
                INSERT INTO table_snapshots (
                    table_id,
                    version,
                    snapshot_json,
                    kind,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (table_id, version, table_json, "periodic", now),
            )
