from __future__ import annotations

from copy import deepcopy
from functools import wraps
from threading import RLock
from typing import Any

from app.table_engine import TableDocument
from app.table_engine_v2.engine import TableEngineV2
from app.table_engine_v2.store_base import TableStoreV2, _is_expired, _now_iso
from app.table_engine_v2.tx import AppliedTx, EngineResult, Transaction


def _locked(method):
    # Cell patches mutate one row in place. Serialize them with whole-table reads and writes.
    @wraps(method)
    def synchronized(self, *args, **kwargs):
        with self._batch_lock:
            return method(self, *args, **kwargs)
    return synchronized


class InMemoryTableStoreV2(TableStoreV2):
    """用于验证完整 AppliedTx 历史和 undo 闭环的内存 store。"""

    def __init__(self, engine: TableEngineV2 | None = None):
        super().__init__(engine=engine)
        self._batch_lock = RLock()
        self._store: dict[str, dict[str, Any]] = {}

    def create_batch(self, records: list[dict[str, Any]]) -> None:
        staged = InMemoryTableStoreV2(self.engine)
        for record in records:
            staged.save_initial_table(**record, overwrite=False)
        with self._batch_lock:
            if len(staged._store) != len(records) or self._store.keys() & staged._store.keys():
                raise ValueError("Duplicate table ID")
            self._store.update(staged._store)

    def replace_source(self, table_id: str, expected: dict, source: dict) -> bool:
        with self._batch_lock:
            state = self._store.get(table_id)
            if not state or state["source"] != expected:
                return False
            state["source"] = deepcopy(source)
            return True

    def save_initial_table(
        self,
        table_id: str,
        table: dict[str, Any],
        *,
        owner_key: str | None = None,
        source: dict[str, Any] | None = None,
        overwrite: bool = True,
    ) -> None:
        self._cleanup_expired()
        now = _now_iso()
        state = {
            "tableId": table_id,
            "createdAt": now,
            "updatedAt": now,
            "ownerKey": owner_key or "",
            "source": deepcopy(source or {}),
            "initialTable": deepcopy(table),
            "table": deepcopy(table),
            "version": table.get("version", 1),
            "history": [],
        }
        with self._batch_lock:
            if overwrite:
                self._store[table_id] = state
            else:
                self._store.setdefault(table_id, state)

    @_locked
    def read_row_slice(self, table_id: str, start: int, count: int):
        self._cleanup_expired()
        state = self._store.get(table_id)
        if not state:
            return None
        table = state["table"]
        rows = table.get("rows") or []
        offset = min(start, max(0, len(rows) - 1))
        return deepcopy({
            "version": table.get("version", 1), "rowCount": len(rows),
            "meta": table.get("meta"), "columns": table.get("columns") or [],
            "columnOrder": table.get("columnOrder") or [], "rows": rows[offset:offset + count],
        })

    @_locked
    def get_table(self, table_id: str) -> dict[str, Any] | None:
        self._cleanup_expired()
        state = self._store.get(table_id)
        if state is None or _is_expired(state):
            self._store.pop(table_id, None)
            return None
        return deepcopy(state["table"])

    @_locked
    def get_state(self, table_id: str) -> dict[str, Any] | None:
        self._cleanup_expired()
        state = self._store.get(table_id)
        if state is None or _is_expired(state):
            self._store.pop(table_id, None)
            return None
        return deepcopy(state)

    @_locked
    def delete_table(self, table_id: str) -> bool:
        self._cleanup_expired()
        return self._store.pop(table_id, None) is not None

    @_locked
    def get_table_metadata(self, table_id: str) -> dict[str, Any] | None:
        self._cleanup_expired()
        state = self._store.get(table_id)
        if state is None or _is_expired(state):
            self._store.pop(table_id, None)
            return None
        return {
            "tableId": table_id,
            "createdAt": state.get("createdAt", ""),
            "updatedAt": state.get("updatedAt", ""),
            "ownerKey": state.get("ownerKey", ""),
            "source": deepcopy(state.get("source") or {}),
            "version": int(state.get("version", 1)),
        }

    @_locked
    def list_table_states(self, *, limit: int = 100) -> list[dict[str, Any]]:
        self._cleanup_expired()
        bounded_limit = max(0, min(int(limit), 500))
        states = sorted(
            self._store.values(),
            key=lambda item: item.get("updatedAt", ""),
            reverse=True,
        )
        return deepcopy(states[:bounded_limit])

    @_locked
    def list_table_metadata(self, *, limit: int = 100, offset: int = 0, workspace_id: str | None = None) -> list[dict[str, Any]]:
        self._cleanup_expired()
        bounded_limit = max(0, min(int(limit), 500))
        states = sorted(
            (state for state in self._store.values() if workspace_id is None or (state.get("source") or {}).get("workspaceId") == workspace_id),
            key=lambda item: (item.get("updatedAt", ""), item.get("tableId", "")),
            reverse=True,
        )
        result: list[dict[str, Any]] = []
        for state in states[max(0, offset):max(0, offset) + bounded_limit]:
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
        return result

    @_locked
    def get_history(self, table_id: str) -> list[dict[str, Any]]:
        self._cleanup_expired()
        state = self._store.get(table_id)
        if state is None or _is_expired(state):
            self._store.pop(table_id, None)
            return []
        return deepcopy(state.get("history", []))

    @_locked
    def get_history_since_version(
        self,
        table_id: str,
        base_version: int,
    ) -> list[dict[str, Any]]:
        self._cleanup_expired()
        state = self._store.get(table_id)
        if state is None or _is_expired(state):
            self._store.pop(table_id, None)
            return []
        return deepcopy(
            self._history_since_version(state.get("history", []), base_version)
        )

    @_locked
    def get_latest_history(self, table_id: str) -> dict[str, Any] | None:
        self._cleanup_expired()
        state = self._store.get(table_id)
        if state is None or _is_expired(state):
            self._store.pop(table_id, None)
            return None
        history = state.get("history", [])
        return deepcopy(history[-1]) if history else None

    @_locked
    def transfer_ownership(
        self,
        *,
        current_owner_key: str,
        new_owner_key: str,
        current_workspace_id: str,
        new_workspace_id: str,
    ) -> list[str]:
        transferred: list[str] = []
        for table_id, state in self._store.items():
            source = state.get("source") or {}
            if (
                state.get("ownerKey") != current_owner_key
                or source.get("workspaceId") != current_workspace_id
            ):
                continue
            acl = deepcopy(source.get("acl") or {})
            acl["owner"] = new_owner_key
            acl["viewers"] = [
                item for item in acl.get("viewers", []) if item != current_owner_key
            ]
            acl["editors"] = [
                item for item in acl.get("editors", []) if item != current_owner_key
            ]
            state["ownerKey"] = new_owner_key
            state["source"] = {
                **deepcopy(source),
                "workspaceId": new_workspace_id,
                "acl": acl,
            }
            state["updatedAt"] = _now_iso()
            transferred.append(table_id)
        return transferred

    @_locked
    def replay_table(self, table_id: str) -> dict[str, Any] | None:
        self._cleanup_expired()
        state = self._store.get(table_id)
        if state is None or _is_expired(state):
            self._store.pop(table_id, None)
            return None

        initial_table = state.get("initialTable")
        if not isinstance(initial_table, dict):
            return None

        history_raw = state.get("history", [])
        initial_document = TableDocument.from_dict(initial_table)
        applied_history = [AppliedTx.from_dict(entry) for entry in history_raw]
        replayed = self.engine.apply_history(initial_document, applied_history)
        return replayed.to_dict()

    @_locked
    def apply_row_slice(self, table_id: str, tx: Transaction, row_index: int) -> EngineResult:
        from app.table_engine_v2.row_slice import apply_row_edit

        page = self.read_row_slice(table_id, row_index, 1)
        if not page or not 0 <= row_index < page["rowCount"]:
            return EngineResult(ok=False, error={"type": "conflict", "message": "Row no longer exists"})
        state = self._store[table_id]
        duplicate = self._find_idempotent_transaction_result(state["history"], TableDocument.from_dict(page), tx)
        if duplicate:
            return duplicate
        result = apply_row_edit(self.engine, page, tx)
        if result.ok:
            patch = result.document.to_dict()
            state["table"]["rows"][row_index]["cells"] = deepcopy(patch["rows"][0]["cells"])
            state["version"] = state["table"]["version"] = patch["version"]
            state["updatedAt"] = _now_iso()
            state["history"].append(result.applied_tx.to_dict())
        return result

    @_locked
    def apply_transaction(
        self,
        table_id: str,
        tx: Transaction | dict[str, Any],
    ) -> EngineResult:
        self._cleanup_expired()
        state = self._store.get(table_id)
        if state is None or _is_expired(state):
            self._store.pop(table_id, None)
            return EngineResult(
                ok=False,
                error={"type": "error", "message": f"表格不存在: {table_id}"},
            )

        document = TableDocument.from_dict(state["table"])
        if isinstance(tx, dict):
            tx = Transaction.from_dict(tx)

        idempotent_result = self._find_idempotent_transaction_result(
            state.get("history", []),
            document,
            tx,
        )
        if idempotent_result is not None:
            return idempotent_result

        version_conflict = self._build_version_conflict_error(
            state.get("history", []),
            document,
            tx,
        )
        if version_conflict is not None:
            return EngineResult(ok=False, error=version_conflict)

        result = self.engine.apply_transaction(document, tx)
        if not result.ok or result.document is None or result.applied_tx is None:
            return result

        self._append_success(state, result.document.to_dict(), result.applied_tx)
        return result

    @_locked
    def undo_last(self, table_id: str, *, tx_id: str | None = None) -> EngineResult:
        self._cleanup_expired()
        state = self._store.get(table_id)
        if state is None or _is_expired(state):
            self._store.pop(table_id, None)
            return EngineResult(
                ok=False,
                error={"type": "error", "message": f"表格不存在: {table_id}"},
            )

        history = state.get("history", [])
        if not history:
            return EngineResult(
                ok=False,
                error={"type": "error", "message": "没有可撤销的历史"},
            )

        last_applied_tx = AppliedTx.from_dict(history[-1])
        current_table = TableDocument.from_dict(state["table"])
        reverse_tx = self.engine.generate_reverse_transaction(
            last_applied_tx,
            base_version=current_table.version,
            tx_id=tx_id,
        )
        result = self.engine.apply_transaction(current_table, reverse_tx)
        if not result.ok or result.document is None or result.applied_tx is None:
            return result

        self._append_success(state, result.document.to_dict(), result.applied_tx)
        return result

    def _append_success(
        self,
        state: dict[str, Any],
        table: dict[str, Any],
        applied_tx: AppliedTx,
    ) -> None:
        state["updatedAt"] = _now_iso()
        state["table"] = deepcopy(table)
        state["version"] = table.get("version", state.get("version", 1))
        state.setdefault("history", []).append(applied_tx.to_dict())

    @_locked
    def _cleanup_expired(self) -> None:
        to_delete = [
            table_id
            for table_id, state in self._store.items()
            if _is_expired(state)
        ]
        for table_id in to_delete:
            self._store.pop(table_id, None)
