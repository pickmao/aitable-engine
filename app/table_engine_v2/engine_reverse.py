from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.table_engine.schema import TableDocument
from app.table_engine_v2.engine_helpers import (
    _cell_key,
    _resolve_reverse_column_ref,
    _resolve_reverse_row_ref,
)
from app.table_engine_v2.tx import (
    AppliedTx,
    Diff,
    Op,
    SnapshotValue,
    Target,
    Transaction,
    TxMeta,
)


class TableReverseTransactionMixin:
    def generate_reverse_transaction(
            self,
            applied_tx: AppliedTx,
            base_version: int,
            *,
            tx_id: str | None = None,
        ) -> Transaction:
            reverse_ops: list[Op] = []
            needs_row_order_restore = False
            needs_column_order_restore = False

            for op in reversed(applied_tx.original_tx.ops):
                if op.op_type in {"merge_cells", "unmerge_cells", "restore_merges"}:
                    continue

                if op.op_type in {"format_cells", "restore_cell_formats"}:
                    cells = []
                    for cell in op.params["cells"]:
                        row_format = applied_tx.before.rows[cell["row_id"]].value.get("format") or {}
                        cells.append({**cell, "format": deepcopy((row_format.get("cellFormats") or {}).get(cell["column_key"]))})
                    reverse_ops.append(Op(op_type="restore_cell_formats", params={"cells": cells}))
                    continue
                if op.op_type == "rename_column":
                    column_id = _resolve_reverse_column_ref(op.target)
                    reverse_ops.append(Op(op_type="rename_column", target=Target(by="id", value=column_id), params={"title": applied_tx.before.columns[column_id].value["title"]}))
                    continue

                if op.op_type == "update_cell":
                    if op.target is None:
                        raise ValueError("update_cell 缺少 target，无法生成 reverse transaction")
                    row_id = _resolve_reverse_row_ref(op.target)
                    column_key = op.params.get("column_key", "")
                    if not column_key:
                        raise ValueError("update_cell 缺少 column_key，无法生成 reverse transaction")
                    cell_ref = _cell_key(row_id, column_key)
                    snapshot = applied_tx.before.cells[cell_ref]
                    value = snapshot.value if snapshot.exists else None
                    reverse_ops.append(
                        Op(
                            op_type="update_cell",
                            target=Target(by="id", value=row_id),
                            params={
                                "column_key": column_key,
                                "value": value,
                            },
                        )
                    )
                    continue

                if op.op_type == "batch_update":
                    updates = op.params.get("updates", [])
                    if not isinstance(updates, list):
                        raise ValueError("batch_update.updates 非法，无法生成 reverse transaction")

                    reverse_updates: list[dict[str, Any]] = []
                    for update in updates:
                        if not isinstance(update, dict):
                            raise ValueError("batch_update.update 非法，无法生成 reverse transaction")
                        target_data = update.get("target")
                        if not isinstance(target_data, dict):
                            raise ValueError("batch_update.update 缺少 target，无法生成 reverse transaction")
                        target = Target.from_dict(target_data)
                        row_id = _resolve_reverse_row_ref(target)
                        column_key = update.get("column_key", "")
                        if not column_key:
                            raise ValueError("batch_update.update 缺少 column_key，无法生成 reverse transaction")
                        cell_ref = _cell_key(row_id, column_key)
                        snapshot = applied_tx.before.cells[cell_ref]
                        reverse_updates.append(
                            {
                                "target": {"by": "id", "value": row_id},
                                "column_key": column_key,
                                "value": snapshot.value if snapshot.exists else None,
                            }
                        )

                    reverse_ops.append(
                        Op(
                            op_type="batch_update",
                            params={"updates": reverse_updates},
                        )
                    )
                    continue

                if op.op_type == "add_row":
                    row_id = op.params.get("row_id", "")
                    if not row_id:
                        raise ValueError("add_row 缺少 row_id，无法生成 reverse transaction")
                    reverse_ops.append(
                        Op(
                            op_type="delete_row",
                            target=Target(by="id", value=row_id),
                        )
                    )
                    continue

                if op.op_type == "resize_row":
                    if op.target is None:
                        raise ValueError("resize_row 缺少 target，无法生成 reverse transaction")
                    row_id = _resolve_reverse_row_ref(op.target)
                    snapshot = applied_tx.before.rows.get(row_id)
                    if snapshot is None or not snapshot.exists or not isinstance(snapshot.value, dict):
                        raise ValueError("resize_row 缺少 before row snapshot，无法生成 reverse transaction")
                    row_format = snapshot.value.get("format")
                    height_px = row_format.get("heightPx") if isinstance(row_format, dict) else None
                    reverse_ops.append(
                        Op(
                            op_type="resize_row",
                            target=Target(by="id", value=row_id),
                            params={"height_px": height_px},
                        )
                    )
                    continue

                if op.op_type == "delete_row":
                    if op.target is None:
                        raise ValueError("delete_row 缺少 target，无法生成 reverse transaction")
                    row_id = _resolve_reverse_row_ref(op.target)
                    snapshot = applied_tx.before.rows[row_id]
                    if not snapshot.exists or not isinstance(snapshot.value, dict):
                        raise ValueError("delete_row 缺少 before row snapshot，无法生成 reverse transaction")
                    reverse_ops.append(
                        Op(
                            op_type="add_row",
                            params={
                                "row_id": snapshot.value["id"],
                                "cells": deepcopy(snapshot.value.get("cells", {})),
                                **(
                                    {"format": deepcopy(snapshot.value.get("format"))}
                                    if "format" in snapshot.value
                                    else {}
                                ),
                            },
                        )
                    )
                    needs_row_order_restore = True
                    continue

                if op.op_type == "move_row":
                    if applied_tx.before.row_order is None:
                        raise ValueError("move_row 缺少 before.row_order，无法生成 reverse transaction")
                    reverse_ops.append(
                        Op(
                            op_type="restore_row_order",
                            params={
                                "row_ids": deepcopy(applied_tx.before.row_order.value or []),
                            },
                        )
                    )
                    continue

                if op.op_type == "add_column":
                    column = op.params.get("column", {})
                    column_id = column.get("id", "")
                    if not column_id:
                        raise ValueError("add_column 缺少 column.id，无法生成 reverse transaction")
                    reverse_ops.append(
                        Op(
                            op_type="delete_column",
                            target=Target(by="id", value=column_id),
                        )
                    )
                    continue

                if op.op_type == "delete_column":
                    if op.target is None:
                        raise ValueError("delete_column 缺少 target，无法生成 reverse transaction")
                    column_id = str(op.target.value)
                    column_snapshot = applied_tx.before.columns.get(column_id)
                    if column_snapshot is None or not column_snapshot.exists or not isinstance(column_snapshot.value, dict):
                        raise ValueError("delete_column 缺少 before.columns 快照，无法生成 reverse transaction")

                    reverse_ops.append(
                        Op(
                            op_type="add_column",
                            params={"column": deepcopy(column_snapshot.value)},
                        )
                    )
                    needs_column_order_restore = True

                    restore_updates: list[dict[str, Any]] = []
                    column_key = column_snapshot.value.get("key", "")
                    for cell_ref, snapshot in applied_tx.before.cells.items():
                        row_id, cell_column_key = cell_ref.split(":", 1)
                        if cell_column_key != column_key:
                            continue
                        restore_updates.append(
                            {
                                "target": {"by": "id", "value": row_id},
                                "column_key": column_key,
                                "value": snapshot.value if snapshot.exists else None,
                            }
                        )
                    if restore_updates:
                        reverse_ops.append(
                            Op(
                                op_type="batch_update",
                                params={"updates": restore_updates},
                            )
                        )
                    continue

                if op.op_type == "move_column":
                    if applied_tx.before.column_order is None:
                        raise ValueError("move_column 缺少 before.column_order，无法生成 reverse transaction")
                    reverse_ops.append(
                        Op(
                            op_type="restore_column_order",
                            params={
                                "column_ids": deepcopy(applied_tx.before.column_order.value or []),
                            },
                        )
                    )
                    continue

                if op.op_type == "resize_column":
                    if op.target is None:
                        raise ValueError("resize_column 缺少 target，无法生成 reverse transaction")
                    column_id = _resolve_reverse_column_ref(op.target)
                    snapshot = applied_tx.before.columns.get(column_id)
                    if snapshot is None or not snapshot.exists or not isinstance(snapshot.value, dict):
                        raise ValueError("resize_column 缺少 before column snapshot，无法生成 reverse transaction")
                    column_format = snapshot.value.get("format")
                    width_px = column_format.get("widthPx") if isinstance(column_format, dict) else None
                    reverse_ops.append(
                        Op(
                            op_type="resize_column",
                            target=Target(by="id", value=column_id),
                            params={"width_px": width_px},
                        )
                    )
                    continue

                if op.op_type == "restore_column_order":
                    if applied_tx.before.column_order is None:
                        raise ValueError("restore_column_order 缺少 before.column_order，无法生成 reverse transaction")
                    reverse_ops.append(
                        Op(
                            op_type="restore_column_order",
                            params={
                                "column_ids": deepcopy(applied_tx.before.column_order.value or []),
                            },
                        )
                    )
                    continue

                if op.op_type == "restore_row_order":
                    if applied_tx.before.row_order is None:
                        raise ValueError("restore_row_order 缺少 before.row_order，无法生成 reverse transaction")
                    reverse_ops.append(
                        Op(
                            op_type="restore_row_order",
                            params={
                                "row_ids": deepcopy(applied_tx.before.row_order.value or []),
                            },
                        )
                    )
                    continue

                raise ValueError(f"不支持为 op 生成反向事务: {op.op_type}")

            if needs_row_order_restore:
                if applied_tx.before.row_order is None:
                    raise ValueError("delete_row 缺少 before.row_order，无法生成 reverse transaction")
                reverse_ops.append(
                    Op(
                        op_type="restore_row_order",
                        params={"row_ids": deepcopy(applied_tx.before.row_order.value or [])},
                    )
                )

            if needs_column_order_restore:
                if applied_tx.before.column_order is None:
                    raise ValueError("delete_column 缺少 before.column_order，无法生成 reverse transaction")
                reverse_ops.append(
                    Op(
                        op_type="restore_column_order",
                        params={"column_ids": deepcopy(applied_tx.before.column_order.value or [])},
                    )
                )

            if applied_tx.before.merges is not None:
                reverse_ops.append(
                    Op(
                        op_type="restore_merges",
                        params={
                            "merges": deepcopy(applied_tx.before.merges.value or []),
                        },
                    )
                )

            reverse_meta = TxMeta(
                source="system",
                user_id=applied_tx.meta.user_id,
                request_id=applied_tx.meta.request_id,
                timestamp=applied_tx.meta.timestamp,
            )
            return Transaction(
                id=tx_id or f"{applied_tx.id}:reverse",
                base_version=base_version,
                ops=reverse_ops,
                meta=reverse_meta,
            )

    def _capture_row_order_before(
            self,
            document: TableDocument,
            before: Diff,
        ) -> None:
            if before.row_order is None:
                before.row_order = SnapshotValue(
                    exists=True,
                    value=[item.id for item in document.rows],
                )

    def _capture_column_order_before(
            self,
            document: TableDocument,
            before: Diff,
        ) -> None:
            if before.column_order is None:
                before.column_order = SnapshotValue(
                    exists=True,
                    value=deepcopy(document.column_order),
                )

    def _capture_merges_before(
            self,
            document: TableDocument,
            before: Diff,
        ) -> None:
            if before.merges is None:
                before.merges = SnapshotValue(
                    exists=True,
                    value=deepcopy(document.merges),
                )
