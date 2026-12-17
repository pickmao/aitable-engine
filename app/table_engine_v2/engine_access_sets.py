from __future__ import annotations

from app.table_engine.schema import TableDocument
from app.table_engine_v2.engine_helpers import (
    _dedupe_preserve_order,
    _resolve_column,
    _resolve_row,
)
from app.table_engine_v2.tx import Op, Target, Transaction


class TableAccessSetMixin:
    def infer_read_set(
            self,
            document: TableDocument,
            tx: Transaction,
        ) -> list[str]:
            refs: list[str] = []
            for op in tx.ops:
                refs.extend(self._infer_op_read_refs(document, op))
            return _dedupe_preserve_order(refs)

    def infer_write_set(
            self,
            document: TableDocument,
            tx: Transaction,
        ) -> list[str]:
            refs: list[str] = []
            for op in tx.ops:
                refs.extend(self._infer_op_write_refs(document, op))
            return _dedupe_preserve_order(refs)

    def _infer_op_write_refs(
            self,
            document: TableDocument,
            op: Op,
        ) -> list[str]:
            if op.op_type in {"format_cells", "restore_cell_formats"}:
                cells = op.params.get("cells", [])
                return _dedupe_preserve_order([
                    f"row:{cell['row_id']}" for cell in cells
                    if isinstance(cell, dict) and isinstance(cell.get("row_id"), str)
                ]) if isinstance(cells, list) else []
            if op.op_type == "update_cell":
                if op.target is None:
                    return []
                row = _resolve_row(document, op.target)
                column_key = op.params.get("column_key", "")
                if not column_key:
                    return []
                return [f"cell:{row.id}:{column_key}"]

            if op.op_type == "delete_row":
                if op.target is None:
                    return []
                row = _resolve_row(document, op.target)
                refs = ["row_order", f"row:{row.id}"]
                if any(row.id in merge.get("rowIds", []) for merge in document.merges):
                    refs.append("merges")
                return refs

            if op.op_type == "add_row":
                row_id = op.params.get("row_id")
                refs = ["row_order"] if op.params.get("after") or op.params.get("before") else []
                if row_id:
                    return [*refs, f"row:{row_id}"]
                return [*refs, "row:<new>"]

            if op.op_type == "move_row":
                if op.target is None:
                    return []
                row = _resolve_row(document, op.target)
                return ["row_order", f"row:{row.id}"]

            if op.op_type == "resize_row":
                if op.target is None:
                    return []
                row = _resolve_row(document, op.target)
                return [f"row:{row.id}"]

            if op.op_type == "restore_row_order":
                return ["row_order"]

            if op.op_type == "add_column":
                column = op.params.get("column", {})
                column_id = column.get("id")
                if column_id:
                    return ["column_order", f"column:{column_id}", "merges"]
                return ["column_order", "column:<new>", "merges"]

            if op.op_type == "delete_column":
                if op.target is None:
                    return []
                column = _resolve_column(document, op.target)
                refs = ["column_order", f"column:{column.id}"]
                refs.extend([f"cell:{row.id}:{column.key}" for row in document.rows])
                if any(column.id in merge.get("columnIds", []) for merge in document.merges):
                    refs.append("merges")
                return _dedupe_preserve_order(refs)

            if op.op_type == "move_column":
                if op.target is None:
                    return []
                column = _resolve_column(document, op.target)
                return ["column_order", f"column:{column.id}"]

            if op.op_type in {"resize_column", "rename_column"}:
                if op.target is None:
                    return []
                column = _resolve_column(document, op.target)
                return [f"column:{column.id}"]

            if op.op_type == "restore_column_order":
                return ["column_order"]

            if op.op_type in {"merge_cells", "unmerge_cells", "restore_merges"}:
                merge_id = str(op.params.get("merge_id") or "")
                return ["merges", *([f"merge:{merge_id}"] if merge_id else [])]

            if op.op_type == "batch_update":
                updates = op.params.get("updates", [])
                if not isinstance(updates, list):
                    return []
                refs: list[str] = []
                for update in updates:
                    if not isinstance(update, dict):
                        continue
                    target_data = update.get("target")
                    if not isinstance(target_data, dict):
                        continue
                    target = Target.from_dict(target_data)
                    row = _resolve_row(document, target)
                    column_key = update.get("column_key", "")
                    if not column_key:
                        continue
                    refs.append(f"cell:{row.id}:{column_key}")
                return _dedupe_preserve_order(refs)

            return []

    def _infer_op_read_refs(
            self,
            document: TableDocument,
            op: Op,
        ) -> list[str]:
            if op.op_type == "update_cell":
                return []
            if op.op_type == "batch_update":
                return []
            if op.op_type == "delete_row":
                return []
            if op.op_type == "add_row":
                return []
            if op.op_type == "move_row":
                return []
            if op.op_type == "resize_row":
                return []
            if op.op_type == "restore_row_order":
                return []
            if op.op_type == "add_column":
                return []
            if op.op_type == "delete_column":
                return []
            if op.op_type == "move_column":
                return []
            if op.op_type in {"resize_column", "rename_column"}:
                return []
            if op.op_type == "restore_column_order":
                return []
            if op.op_type in {"merge_cells", "unmerge_cells", "restore_merges"}:
                return []
            return []
