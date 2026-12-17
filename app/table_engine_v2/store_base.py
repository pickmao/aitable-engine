from __future__ import annotations

import json
import uuid
from abc import ABC, abstractmethod
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.table_engine import TableDocument
from app.table_engine_v2.engine import TableEngineV2
from app.table_engine_v2.tx import AppliedTx, EngineResult, Transaction


TTL_SECONDS = 24 * 3600
DEFAULT_SQLITE_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "table_engine_v2.sqlite3"
SNAPSHOT_INTERVAL = 10


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def _is_expired(state: dict[str, Any]) -> bool:
    updated = state.get("updatedAt") or state.get("createdAt") or ""
    if not updated:
        return True
    try:
        dt = datetime.fromisoformat(updated.replace("Z", "+00:00"))
        age = (datetime.now(timezone.utc) - dt).total_seconds()
        return age > TTL_SECONDS
    except Exception:
        return True

def _json_dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))

def _json_loads(data: str | None, default: Any) -> Any:
    if not data:
        return deepcopy(default)
    return json.loads(data)

def _to_iso(value: Any) -> str:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, str):
        return value
    return ""

class TableStoreV2(ABC):
    def __init__(self, engine: TableEngineV2 | None = None):
        self.engine = engine or TableEngineV2()

    def create_batch(self, records: list[dict[str, Any]]) -> None:
        """Insert initial tables together. Existing IDs must never be overwritten."""
        raise NotImplementedError("Batch creation is unavailable for this store")

    def replace_source(self, table_id: str, expected: dict, source: dict) -> bool:
        """Compare-and-swap source metadata without modifying table history."""
        raise NotImplementedError("Metadata updates are unavailable for this store")

    def gen_table_id(self) -> str:
        return "tv2_" + uuid.uuid4().hex[:8]

    @abstractmethod
    def save_initial_table(
        self,
        table_id: str,
        table: dict[str, Any],
        *,
        owner_key: str | None = None,
        source: dict[str, Any] | None = None,
        overwrite: bool = True,
    ) -> None:
        """Save a snapshot. With overwrite disabled, preserve an existing table and its history."""
        raise NotImplementedError

    @abstractmethod
    def get_table(self, table_id: str) -> dict[str, Any] | None:
        raise NotImplementedError

    @abstractmethod
    def get_state(self, table_id: str) -> dict[str, Any] | None:
        raise NotImplementedError

    @abstractmethod
    def delete_table(self, table_id: str) -> bool:
        """Permanently remove a table snapshot and all of its transaction history."""
        raise NotImplementedError

    def get_table_metadata(self, table_id: str) -> dict[str, Any] | None:
        """Return ACL/version metadata without requiring callers to consume history.

        The fallback keeps third-party/test stores compatible. Persistent stores
        override this method with a projection that does not load snapshots.
        """
        state = self.get_state(table_id)
        if state is None:
            return None
        return {
            "tableId": state.get("tableId", table_id),
            "createdAt": state.get("createdAt", ""),
            "updatedAt": state.get("updatedAt", ""),
            "ownerKey": state.get("ownerKey", ""),
            "source": deepcopy(state.get("source") or {}),
            "version": int(state.get("version", 1)),
        }

    @abstractmethod
    def list_table_states(self, *, limit: int = 100) -> list[dict[str, Any]]:
        raise NotImplementedError

    def list_table_metadata(self, *, limit: int = 100, offset: int = 0, workspace_id: str | None = None) -> list[dict[str, Any]]:
        """Return lightweight list projections.

        Concrete persistent stores override this to avoid reading snapshot
        columns. The fallback preserves compatibility for custom stores.
        """
        result: list[dict[str, Any]] = []
        for state in self.list_table_states(limit=limit + max(0, offset)):
            table = state.get("table") if isinstance(state.get("table"), dict) else {}
            meta = table.get("meta") if isinstance(table.get("meta"), dict) else {}
            rows = table.get("rows") if isinstance(table.get("rows"), list) else []
            columns = table.get("columns") if isinstance(table.get("columns"), list) else []
            result.append(
                {
                    "tableId": state.get("tableId", ""),
                    "createdAt": state.get("createdAt", ""),
                    "updatedAt": state.get("updatedAt", ""),
                    "ownerKey": state.get("ownerKey", ""),
                    "source": deepcopy(state.get("source") or {}),
                    "version": int(table.get("version", state.get("version", 1))),
                    "name": str(meta.get("name") or state.get("tableId") or ""),
                    "description": str(meta.get("description") or ""),
                    "rowCount": len(rows),
                    "columnCount": len(columns),
                }
            )
        if workspace_id is not None:
            result = [item for item in result if item["source"].get("workspaceId") == workspace_id]
        return result[max(0, offset):max(0, offset) + limit]

    @abstractmethod
    def get_history(self, table_id: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    def get_history_since_version(
        self,
        table_id: str,
        base_version: int,
    ) -> list[dict[str, Any]]:
        """Return only history entries newer than ``base_version``.

        Persistent stores override this with an indexed query. The fallback
        keeps custom/test stores compatible without changing history semantics.
        """
        return self._history_since_version(self.get_history(table_id), base_version)

    def get_latest_history(self, table_id: str) -> dict[str, Any] | None:
        """Return the newest history entry without requiring callers to scan it."""
        history = self.get_history(table_id)
        return deepcopy(history[-1]) if history else None

    @abstractmethod
    def transfer_ownership(
        self,
        *,
        current_owner_key: str,
        new_owner_key: str,
        current_workspace_id: str,
        new_workspace_id: str,
    ) -> list[str]:
        raise NotImplementedError

    @abstractmethod
    def replay_table(self, table_id: str) -> dict[str, Any] | None:
        raise NotImplementedError

    @abstractmethod
    def apply_transaction(
        self,
        table_id: str,
        tx: Transaction | dict[str, Any],
    ) -> EngineResult:
        raise NotImplementedError

    @abstractmethod
    def undo_last(self, table_id: str, *, tx_id: str | None = None) -> EngineResult:
        raise NotImplementedError

    def _build_version_conflict_error(
        self,
        history: list[dict[str, Any]],
        document: TableDocument,
        tx: Transaction,
    ) -> dict[str, Any] | None:
        current_version = document.version
        if tx.base_version == current_version:
            return None

        if tx.base_version > current_version:
            return {
                "type": "conflict",
                "message": (
                    f"版本冲突：事务基于未来版本 {tx.base_version}，"
                    f"但当前版本为 {current_version}"
                ),
                "reason": "future_version",
                "base_version": tx.base_version,
                "current_version": current_version,
                "detail": {
                    "attemptedReadSet": [],
                    "attemptedWriteSet": [],
                    "conflictingTxIds": [],
                    "conflictingVersions": [],
                    "conflictingWriteSet": [],
                    "overlappingReadSet": [],
                    "overlappingWriteSet": [],
                },
            }

        attempted_read_set = tx.read_set or self.engine.infer_read_set(document, tx)
        attempted_write_set = tx.write_set or self.engine.infer_write_set(document, tx)
        conflicting_entries = self._history_since_version(history, tx.base_version)
        conflicting_write_set = self._collect_conflicting_write_set(conflicting_entries)
        overlapping_read_set = [
            ref
            for ref in attempted_read_set
            if ref in conflicting_write_set
        ]
        overlapping_write_set = [
            ref
            for ref in attempted_write_set
            if ref in conflicting_write_set
        ]
        conflict_reason = "stale_version"
        if overlapping_write_set:
            conflict_reason = "write_conflict"
        elif overlapping_read_set:
            conflict_reason = "read_write_conflict"

        return {
            "type": "conflict",
            "message": (
                f"版本冲突：事务基于版本 {tx.base_version}，"
                f"但当前版本为 {current_version}"
            ),
            "reason": conflict_reason,
            "base_version": tx.base_version,
            "current_version": current_version,
            "detail": {
                "attemptedReadSet": attempted_read_set,
                "attemptedWriteSet": attempted_write_set,
                "conflictingTxIds": [entry.get("id", "") for entry in conflicting_entries],
                "conflictingVersions": [
                    (entry.get("original_tx", {}) or {}).get("base_version", 0) + 1
                    for entry in conflicting_entries
                ],
                "conflictingWriteSet": conflicting_write_set,
                "overlappingReadSet": overlapping_read_set,
                "overlappingWriteSet": overlapping_write_set,
            },
        }

    def _find_idempotent_transaction_result(
        self,
        history: list[dict[str, Any]],
        document: TableDocument,
        tx: Transaction,
    ) -> EngineResult | None:
        if not tx.id:
            return None
        for entry in history:
            if str(entry.get("id") or "") != tx.id:
                continue
            applied_tx = AppliedTx.from_dict(entry)
            original = applied_tx.original_tx
            same_request = (
                original.base_version == tx.base_version
                and [op.to_dict() for op in original.ops]
                == [op.to_dict() for op in tx.ops]
                and original.read_set == tx.read_set
                and original.meta.to_dict() == tx.meta.to_dict()
            )
            if applied_tx.request_fingerprint is not None:
                same_request = applied_tx.request_fingerprint == tx.request_fingerprint()
            if not same_request:
                return EngineResult(
                    ok=False,
                    error={
                        "type": "idempotency_key_reused",
                        "message": (
                            f"Transaction id {tx.id!r} was already used for a different request."
                        ),
                    },
                )
            return EngineResult(
                ok=True,
                document=document,
                applied_tx=applied_tx,
            )
        return None

    def _history_since_version(
        self,
        history: list[dict[str, Any]],
        base_version: int,
    ) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for entry in history:
            original_tx = entry.get("original_tx", {}) or {}
            applied_version = int(original_tx.get("base_version", 0)) + 1
            if applied_version > base_version:
                result.append(entry)
        return result

    def _collect_conflicting_write_set(
        self,
        entries: list[dict[str, Any]],
    ) -> list[str]:
        seen: set[str] = set()
        result: list[str] = []
        for entry in entries:
            original_tx = entry.get("original_tx", {}) or {}
            write_set = original_tx.get("write_set", []) or []
            for ref in write_set:
                if ref in seen:
                    continue
                seen.add(ref)
                result.append(ref)
        return result
