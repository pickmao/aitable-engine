"""
app.services.preview_store_v2 — temporary preview registry for large diffs.

The table engine still produces deterministic transaction previews. This module
stores a windowed/indexed view so API responses can carry a previewId instead of
forcing the frontend or agent to handle an unbounded diff payload.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from typing import Any


DEFAULT_PREVIEW_TTL_SECONDS = 30 * 60
DEFAULT_SAMPLE_LIMIT = 40
MAX_PAGE_LIMIT = 200


def _now() -> float:
    return time.time()


def _risk_level(total_changes: int, affected_tables: int = 1) -> str:
    if affected_tables > 3 or total_changes >= 500:
        return "high"
    if affected_tables > 1 or total_changes >= 100:
        return "medium"
    return "low"


def _changes_by_type(changes: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for change in changes:
        change_type = str(change.get("type") or "unknown")
        counts[change_type] = counts.get(change_type, 0) + 1
    return counts


def build_preview_ref_v2(
    *,
    table_id: str,
    table_name: str,
    preview: dict[str, Any],
    actor_user_id: str,
    request_transaction: dict[str, Any] | None = None,
    sample_limit: int = DEFAULT_SAMPLE_LIMIT,
) -> dict[str, Any]:
    changes = preview.get("changes", []) if isinstance(preview, dict) else []
    if not isinstance(changes, list):
        changes = []
    bounded_sample_limit = max(1, min(int(sample_limit), MAX_PAGE_LIMIT))
    total_changes = len(changes)
    change_summary = preview.get("changeSummary", {})
    if not isinstance(change_summary, dict):
        change_summary = {}
    summary = {
        "affectedTables": 1,
        "totalChanges": total_changes,
        "totalOps": len(preview.get("transaction", {}).get("ops", []) or [])
        if isinstance(preview.get("transaction"), dict)
        else 0,
        "riskLevel": _risk_level(total_changes),
        "tables": [
            {
                "tableId": table_id,
                "tableName": table_name or table_id,
                "rowChanges": int(change_summary.get("rowCount") or 0),
                "cellChanges": int(change_summary.get("cellCount") or 0),
                "columnChanges": int(change_summary.get("columnCount") or 0),
                "totalChanges": total_changes,
                "changeTypes": _changes_by_type(changes),
                "riskLevel": _risk_level(total_changes),
            }
        ],
    }
    window = {
        "tableId": table_id,
        "offset": 0,
        "limit": bounded_sample_limit,
        "total": total_changes,
        "changes": deepcopy(changes[:bounded_sample_limit]),
        "hasMore": total_changes > bounded_sample_limit,
    }
    return {
        "previewId": "prv_" + uuid.uuid4().hex[:12],
        "actorUserId": actor_user_id,
        "tableId": table_id,
        "transaction": deepcopy(request_transaction or preview.get("transaction")),
        "createdAt": _now(),
        "expiresAt": _now() + DEFAULT_PREVIEW_TTL_SECONDS,
        "summary": summary,
        "window": window,
        "tables": {
            table_id: {
                "tableId": table_id,
                "tableName": table_name or table_id,
                "changes": deepcopy(changes),
            }
        },
    }


class _PreviewStore:
    def get(self, preview_id: str) -> dict[str, Any] | None:
        raise NotImplementedError

    def get_page(
        self,
        *,
        preview_id: str,
        table_id: str,
        offset: int = 0,
        limit: int = 50,
    ) -> dict[str, Any] | None:
        record = self.get(preview_id)
        if record is None:
            return None
        table_record = (record.get("tables") or {}).get(table_id)
        if not isinstance(table_record, dict):
            return None
        changes = table_record.get("changes", [])
        if not isinstance(changes, list):
            changes = []
        bounded_offset = max(0, int(offset))
        bounded_limit = max(1, min(int(limit), MAX_PAGE_LIMIT))
        end = bounded_offset + bounded_limit
        return {
            "previewId": preview_id,
            "tableId": table_id,
            "tableName": table_record.get("tableName") or table_id,
            "offset": bounded_offset,
            "limit": bounded_limit,
            "total": len(changes),
            "changes": deepcopy(changes[bounded_offset:end]),
            "hasMore": end < len(changes),
        }


class InMemoryPreviewStoreV2(_PreviewStore):
    def __init__(self) -> None:
        self._records: dict[str, dict[str, Any]] = {}

    def put(self, record: dict[str, Any]) -> dict[str, Any]:
        self._cleanup_expired()
        preview_id = str(record.get("previewId") or "")
        if not preview_id:
            raise ValueError("previewId is required")
        self._records[preview_id] = deepcopy(record)
        return deepcopy(record)

    def get(self, preview_id: str) -> dict[str, Any] | None:
        self._cleanup_expired()
        return deepcopy(self._records.get(preview_id))

    def discard(self, preview_id: str, *, actor_user_id: str) -> bool:
        self._cleanup_expired()
        record = self._records.get(preview_id)
        if record is None or record.get("actorUserId") != actor_user_id:
            return False
        self._records.pop(preview_id, None)
        return True

    def discard_for_table(self, table_id: str) -> int:
        self._cleanup_expired()
        preview_ids = [
            preview_id
            for preview_id, record in self._records.items()
            if str(record.get("tableId") or "") == table_id
        ]
        for preview_id in preview_ids:
            self._records.pop(preview_id, None)
        return len(preview_ids)

    def _cleanup_expired(self) -> None:
        now = _now()
        expired = [
            preview_id
            for preview_id, record in self._records.items()
            if float(record.get("expiresAt") or 0) < now
        ]
        for preview_id in expired:
            self._records.pop(preview_id, None)


class SqlitePreviewStoreV2(_PreviewStore):
    """Share expiring previews between the local API and MCP processes."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS previews (
                preview_id TEXT PRIMARY KEY,
                table_id TEXT NOT NULL,
                actor_user_id TEXT NOT NULL,
                expires_at REAL NOT NULL,
                record_json TEXT NOT NULL
            )""")
            conn.execute("CREATE INDEX IF NOT EXISTS preview_expires_at ON previews (expires_at)")
            conn.execute("CREATE INDEX IF NOT EXISTS preview_table_id ON previews (table_id)")

    def put(self, record: dict[str, Any]) -> dict[str, Any]:
        preview_id = str(record.get("previewId") or "")
        if not preview_id:
            raise ValueError("previewId is required")
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("DELETE FROM previews WHERE expires_at < ?", (_now(),))
            conn.execute("""INSERT OR REPLACE INTO previews
                (preview_id, table_id, actor_user_id, expires_at, record_json) VALUES (?, ?, ?, ?, ?)
            """, (preview_id, str(record.get("tableId") or ""), str(record.get("actorUserId") or ""),
                  float(record.get("expiresAt") or 0), json.dumps(record, ensure_ascii=False, default=str)))
        return deepcopy(record)

    def get(self, preview_id: str) -> dict[str, Any] | None:
        with closing(sqlite3.connect(self.path)) as conn:
            row = conn.execute("SELECT record_json FROM previews WHERE preview_id = ? AND expires_at >= ?",
                               (preview_id, _now())).fetchone()
        return json.loads(row[0]) if row else None

    def discard(self, preview_id: str, *, actor_user_id: str) -> bool:
        with closing(sqlite3.connect(self.path)) as conn, conn:
            deleted = conn.execute("DELETE FROM previews WHERE preview_id = ? AND actor_user_id = ? AND expires_at >= ?",
                                   (preview_id, actor_user_id, _now())).rowcount
        return deleted > 0

    def discard_for_table(self, table_id: str) -> int:
        with closing(sqlite3.connect(self.path)) as conn, conn:
            return conn.execute("DELETE FROM previews WHERE table_id = ? AND expires_at >= ?",
                                (table_id, _now())).rowcount


def _build_preview_store() -> InMemoryPreviewStoreV2 | SqlitePreviewStoreV2:
    path = (os.getenv("AITABLE_PREVIEW_SQLITE_PATH") or "").strip()
    return SqlitePreviewStoreV2(path) if path else InMemoryPreviewStoreV2()


_preview_store_v2 = _build_preview_store()


def get_preview_store_v2() -> InMemoryPreviewStoreV2 | SqlitePreviewStoreV2:
    return _preview_store_v2


def reset_preview_store_v2(
    store: InMemoryPreviewStoreV2 | SqlitePreviewStoreV2 | None = None,
) -> InMemoryPreviewStoreV2 | SqlitePreviewStoreV2:
    global _preview_store_v2
    _preview_store_v2 = store or _build_preview_store()
    return _preview_store_v2


def register_preview_v2(
    *,
    table_id: str,
    table_name: str,
    preview: dict[str, Any],
    actor_user_id: str,
    request_transaction: dict[str, Any] | None = None,
) -> dict[str, Any]:
    record = build_preview_ref_v2(
        table_id=table_id,
        table_name=table_name,
        preview=preview,
        actor_user_id=actor_user_id,
        request_transaction=request_transaction,
    )
    get_preview_store_v2().put(record)
    return {
        "previewId": record["previewId"],
        "summary": record["summary"],
        "window": record["window"],
        "expiresAt": record["expiresAt"],
    }


def validate_preview_for_apply_v2(
    *,
    preview_id: str,
    table_id: str,
    actor_user_id: str,
    ops: list[dict[str, Any]],
    tx_id: str | None,
    base_version: int | None,
) -> dict[str, Any] | None:
    record = get_preview_store_v2().get(preview_id)
    if record is None:
        return {
            "type": "preview_expired_or_missing",
            "message": "The preview expired or no longer exists. Generate a new preview.",
            "statusCode": 409,
        }
    if record.get("actorUserId") != actor_user_id or record.get("tableId") != table_id:
        return {
            "type": "preview_mismatch",
            "message": "The preview does not belong to this user or target table.",
            "statusCode": 409,
        }
    transaction = (
        record.get("transaction")
        if isinstance(record.get("transaction"), dict)
        else {}
    )
    expected_tx_id = transaction.get("id")
    expected_base_version = transaction.get("base_version")
    expected_ops = transaction.get("ops") or []
    if (
        (tx_id is not None and expected_tx_id != tx_id)
        or (base_version is not None and expected_base_version != base_version)
        or expected_ops != ops
    ):
        return {
            "type": "preview_mismatch",
            "message": "The apply payload does not match the generated preview.",
            "statusCode": 409,
        }
    return None
