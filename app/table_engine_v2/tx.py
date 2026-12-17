"""
app.table_engine_v2.tx — v2 原型事务 / history 模型
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal


OpType = Literal[
    "update_cell",
    "batch_update",
    "add_row",
    "delete_row",
    "move_row",
    "resize_row",
    "restore_row_order",
    "add_column",
    "delete_column",
    "move_column",
    "resize_column",
    "rename_column",
    "format_cells",
    "restore_cell_formats",
    "restore_column_order",
    "merge_cells",
    "unmerge_cells",
    "restore_merges",
]


@dataclass
class Target:
    by: Literal["id", "index"]
    value: Any

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Target":
        return cls(
            by=data.get("by", "id"),
            value=data.get("value"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {"by": self.by, "value": self.value}


@dataclass
class TxMeta:
    source: Literal["human", "agent", "system", "form_submission"] = "human"
    user_id: str | None = None
    request_id: str | None = None
    timestamp: int | None = None
    change_set_id: str | None = None
    approval_mode: str | None = None
    approval_state: str | None = None
    form_id: str | None = None
    form_version: int | None = None
    submission_id: str | None = None
    actor_type: str | None = None
    history_session_id: str | None = None
    undo_of_transaction_id: str | None = None
    redo_of_transaction_id: str | None = None
    history_root_transaction_id: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "TxMeta":
        if not data:
            return cls()
        return cls(
            source=data.get("source", "human"),
            user_id=data.get("user_id"),
            request_id=data.get("request_id"),
            timestamp=data.get("timestamp"),
            change_set_id=data.get("change_set_id"),
            approval_mode=data.get("approval_mode"),
            approval_state=data.get("approval_state"),
            form_id=data.get("form_id"),
            form_version=data.get("form_version"),
            submission_id=data.get("submission_id"),
            actor_type=data.get("actor_type"),
            history_session_id=data.get("history_session_id"),
            undo_of_transaction_id=data.get("undo_of_transaction_id"),
            redo_of_transaction_id=data.get("redo_of_transaction_id"),
            history_root_transaction_id=data.get("history_root_transaction_id"),
        )

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"source": self.source}
        if self.user_id is not None:
            result["user_id"] = self.user_id
        if self.request_id is not None:
            result["request_id"] = self.request_id
        if self.timestamp is not None:
            result["timestamp"] = self.timestamp
        if self.change_set_id is not None:
            result["change_set_id"] = self.change_set_id
        if self.approval_mode is not None:
            result["approval_mode"] = self.approval_mode
        if self.approval_state is not None:
            result["approval_state"] = self.approval_state
        if self.form_id is not None:
            result["form_id"] = self.form_id
        if self.form_version is not None:
            result["form_version"] = self.form_version
        if self.submission_id is not None:
            result["submission_id"] = self.submission_id
        if self.actor_type is not None:
            result["actor_type"] = self.actor_type
        for key in ("history_session_id", "undo_of_transaction_id", "redo_of_transaction_id", "history_root_transaction_id"):
            value = getattr(self, key)
            if value is not None:
                result[key] = value
        return result


@dataclass
class Op:
    op_type: OpType
    target: Target | None = None
    params: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Op":
        target_data = data.get("target")
        target = Target.from_dict(target_data) if isinstance(target_data, dict) else None

        params = {k: v for k, v in data.items() if k not in ("op", "target")}
        return cls(
            op_type=data.get("op", ""),
            target=target,
            params=params,
        )

    def to_dict(self) -> dict[str, Any]:
        result = {"op": self.op_type}
        if self.target is not None:
            result["target"] = self.target.to_dict()
        result.update(self.params)
        return result


@dataclass
class Transaction:
    id: str
    base_version: int
    ops: list[Op] = field(default_factory=list)
    read_set: list[str] = field(default_factory=list)
    write_set: list[str] = field(default_factory=list)
    meta: TxMeta = field(default_factory=TxMeta)

    def request_fingerprint(self) -> str:
        """Identify the caller's request before execution normalizes its operations."""
        payload = {
            "base_version": self.base_version,
            "ops": [op.to_dict() for op in self.ops],
            "read_set": self.read_set,
            "meta": self.meta.to_dict(),
        }
        def encode_date(value: Any) -> str:
            if isinstance(value, (date, datetime)):
                return value.isoformat()
            raise TypeError(f"Unsupported transaction value: {type(value).__name__}")

        encoded = json.dumps(
            payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
            default=encode_date,
        )
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Transaction":
        ops_data = data.get("ops", [])
        return cls(
            id=data.get("id", ""),
            base_version=data.get("base_version", 0),
            ops=[Op.from_dict(op) for op in ops_data],
            read_set=list(data.get("read_set", [])),
            write_set=list(data.get("write_set", [])),
            meta=TxMeta.from_dict(data.get("meta")),
        )

    def to_dict(self) -> dict[str, Any]:
        result = {
            "id": self.id,
            "base_version": self.base_version,
            "ops": [op.to_dict() for op in self.ops],
        }
        if self.read_set:
            result["read_set"] = self.read_set
        if self.write_set:
            result["write_set"] = self.write_set
        meta_dict = self.meta.to_dict()
        if meta_dict:
            result["meta"] = meta_dict
        return result


@dataclass
class SnapshotValue:
    exists: bool
    value: Any = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SnapshotValue":
        return cls(
            exists=bool(data.get("exists", False)),
            value=data.get("value"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {"exists": self.exists, "value": self.value}


@dataclass
class Diff:
    cells: dict[str, SnapshotValue] = field(default_factory=dict)
    rows: dict[str, SnapshotValue] = field(default_factory=dict)
    columns: dict[str, SnapshotValue] = field(default_factory=dict)
    row_order: SnapshotValue | None = None
    column_order: SnapshotValue | None = None
    merges: SnapshotValue | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Diff":
        cells_data = data.get("cells", {})
        rows_data = data.get("rows", {})
        columns_data = data.get("columns", {})
        return cls(
            cells={
                key: SnapshotValue.from_dict(value)
                for key, value in cells_data.items()
            },
            rows={
                key: SnapshotValue.from_dict(value)
                for key, value in rows_data.items()
            },
            columns={
                key: SnapshotValue.from_dict(value)
                for key, value in columns_data.items()
            },
            row_order=SnapshotValue.from_dict(data["row_order"]) if "row_order" in data else None,
            column_order=SnapshotValue.from_dict(data["column_order"]) if "column_order" in data else None,
            merges=SnapshotValue.from_dict(data["merges"]) if "merges" in data else None,
        )

    def to_dict(self) -> dict[str, Any]:
        result = {
            "cells": {
                key: value.to_dict()
                for key, value in self.cells.items()
            },
            "rows": {
                key: value.to_dict()
                for key, value in self.rows.items()
            },
            "columns": {
                key: value.to_dict()
                for key, value in self.columns.items()
            },
        }
        if self.row_order is not None:
            result["row_order"] = self.row_order.to_dict()
        if self.column_order is not None:
            result["column_order"] = self.column_order.to_dict()
        if self.merges is not None:
            result["merges"] = self.merges.to_dict()
        return result


@dataclass
class AppliedTx:
    id: str
    original_tx: Transaction
    before: Diff
    after: Diff
    meta: TxMeta
    request_fingerprint: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppliedTx":
        return cls(
            id=data.get("id", ""),
            original_tx=Transaction.from_dict(data.get("original_tx", {})),
            before=Diff.from_dict(data.get("before", {})),
            after=Diff.from_dict(data.get("after", {})),
            meta=TxMeta.from_dict(data.get("meta")),
            request_fingerprint=data.get("request_fingerprint"),
        )

    def to_dict(self) -> dict[str, Any]:
        result = {
            "id": self.id,
            "original_tx": self.original_tx.to_dict(),
            "before": self.before.to_dict(),
            "after": self.after.to_dict(),
            "meta": self.meta.to_dict(),
        }
        if self.request_fingerprint is not None:
            result["request_fingerprint"] = self.request_fingerprint
        return result


@dataclass
class EngineResult:
    ok: bool
    document: Any = None
    applied_tx: AppliedTx | None = None
    error: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        if self.ok:
            return {
                "ok": True,
                "document": self.document.to_dict() if self.document else None,
                "applied_tx": self.applied_tx.to_dict() if self.applied_tx else None,
            }
        return {
            "ok": False,
            "error": self.error,
        }
