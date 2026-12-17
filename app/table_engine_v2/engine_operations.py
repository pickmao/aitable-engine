from __future__ import annotations

import hashlib
import json
import math
import re
from copy import deepcopy
from datetime import date, datetime
from typing import Any

from app.table_engine.schema import ColumnMeta, RowData, TableDocument
from app.table_engine_v2.engine_helpers import (
    _cell_key,
    _column_snapshot,
    _dedupe_preserve_order,
    _gen_col_id,
    _gen_row_id,
    _resolve_column,
    _resolve_column_optional,
    _resolve_row,
    _resolve_row_optional,
    _row_snapshot,
)
from app.table_engine_v2.engine_formatting import TableFormattingMixin
from app.table_engine_v2.errors import OpExecutionError
from app.table_engine_v2.tx import Diff, Op, SnapshotValue, Target


_NUMBER_TEXT_PATTERN = re.compile(
    r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$"
)
_BOOLEAN_TRUE_TEXT = frozenset({"true", "1", "yes", "y", "on", "是", "真"})
_BOOLEAN_FALSE_TEXT = frozenset({"false", "0", "no", "n", "off", "否", "假"})
_MIN_COLUMN_WIDTH_PX = 80
_MAX_COLUMN_WIDTH_PX = 640
_MIN_ROW_HEIGHT_PX = 32
_MAX_ROW_HEIGHT_PX = 320


class TableOperationExecutorMixin(TableFormattingMixin):
    def _normalize_cell_value(
            self,
            document: TableDocument,
            column_key: str,
            value: Any,
            *,
            op_type: str,
            op_index: int,
            value_path: str,
        ) -> Any:
            column = document.get_column_by_key(column_key)
            if column is None:
                raise OpExecutionError(
                    op_type,
                    op_index,
                    f"列 key「{column_key}」不存在",
                )

            if value is None:
                return value

            if column.type == "number":
                return self._normalize_number_value(
                    value,
                    op_type=op_type,
                    op_index=op_index,
                    value_path=value_path,
                )
            if column.type == "date":
                return self._normalize_date_value(
                    value,
                    op_type=op_type,
                    op_index=op_index,
                    value_path=value_path,
                )
            if column.type == "boolean":
                return self._normalize_boolean_value(
                    value,
                    op_type=op_type,
                    op_index=op_index,
                    value_path=value_path,
                )
            if column.type == "select":
                return self._normalize_select_value(
                    column,
                    value,
                    op_type=op_type,
                    op_index=op_index,
                    value_path=value_path,
                )
            return value

    def _normalize_number_value(
            self,
            value: Any,
            *,
            op_type: str,
            op_index: int,
            value_path: str,
        ) -> int | float | None:
            if isinstance(value, bool):
                raise OpExecutionError(
                    op_type,
                    op_index,
                    f"{value_path} 必须是 number，不能使用 boolean",
                )

            if isinstance(value, int):
                return value

            if isinstance(value, float):
                if math.isfinite(value):
                    return value
                raise OpExecutionError(
                    op_type,
                    op_index,
                    f"{value_path} 必须是有限 number",
                )

            if isinstance(value, str):
                text = value.strip()
                if not text:
                    return None
                if not _NUMBER_TEXT_PATTERN.fullmatch(text):
                    raise OpExecutionError(
                        op_type,
                        op_index,
                        f"{value_path} 无法转换为 number: {value!r}",
                    )
                normalized = (
                    float(text)
                    if any(marker in text.lower() for marker in (".", "e"))
                    else int(text)
                )
                if isinstance(normalized, float) and not math.isfinite(normalized):
                    raise OpExecutionError(
                        op_type,
                        op_index,
                        f"{value_path} 必须是有限 number",
                    )
                return normalized

            raise OpExecutionError(
                op_type,
                op_index,
                f"{value_path} 无法转换为 number: {value!r}",
            )

    def _normalize_date_value(
            self,
            value: Any,
            *,
            op_type: str,
            op_index: int,
            value_path: str,
        ) -> str | None:
            if isinstance(value, datetime):
                return value.date().isoformat()
            if isinstance(value, date):
                return value.isoformat()
            if not isinstance(value, str):
                raise OpExecutionError(
                    op_type,
                    op_index,
                    f"{value_path} 无法转换为 date: {value!r}",
                )
            text = value.strip()
            if not text:
                return None
            try:
                normalized = date.fromisoformat(text)
            except ValueError as exc:
                raise OpExecutionError(
                    op_type,
                    op_index,
                    f"{value_path} 必须是 ISO 日期 YYYY-MM-DD: {value!r}",
                ) from exc
            return normalized.isoformat()

    def _normalize_boolean_value(
            self,
            value: Any,
            *,
            op_type: str,
            op_index: int,
            value_path: str,
        ) -> bool | None:
            if isinstance(value, bool):
                return value
            if isinstance(value, int) and value in {0, 1}:
                return bool(value)
            if isinstance(value, str):
                text = value.strip().casefold()
                if not text:
                    return None
                if text in _BOOLEAN_TRUE_TEXT:
                    return True
                if text in _BOOLEAN_FALSE_TEXT:
                    return False
            raise OpExecutionError(
                op_type,
                op_index,
                f"{value_path} 无法转换为 boolean: {value!r}",
            )

    def _normalize_select_value(
            self,
            column: ColumnMeta,
            value: Any,
            *,
            op_type: str,
            op_index: int,
            value_path: str,
        ) -> str | None:
            if not isinstance(value, str):
                raise OpExecutionError(
                    op_type,
                    op_index,
                    f"{value_path} 无法转换为 select: {value!r}",
                )
            text = value.strip()
            if not text:
                return None

            column_format = column.format if isinstance(column.format, dict) else {}
            raw_options = column_format.get("options")
            if raw_options is None:
                raw_options = column_format.get("choices")
            if not isinstance(raw_options, list) or not raw_options:
                return text

            option_pairs: list[tuple[str, str]] = []
            for option in raw_options:
                if isinstance(option, dict):
                    canonical = option.get(
                        "value",
                        option.get("id", option.get("label")),
                    )
                    label = option.get("label", canonical)
                else:
                    canonical = option
                    label = option
                if canonical is None:
                    continue
                canonical_text = str(canonical)
                option_pairs.append((canonical_text, str(label)))

            folded = text.casefold()
            for canonical, label in option_pairs:
                if folded in {canonical.casefold(), label.casefold()}:
                    return canonical

            allowed = ", ".join(canonical for canonical, _ in option_pairs)
            raise OpExecutionError(
                op_type,
                op_index,
                f"{value_path} 不是 select 允许值，可选值: {allowed}",
            )

    def _apply_single_op(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
            before: Diff,
            after: Diff,
        ) -> list[str]:
            if op.op_type in {"format_cells", "restore_cell_formats"}:
                return self._op_format_cells(document, op, op_index, before, after)
            if op.op_type == "rename_column":
                return self._op_rename_column(document, op, op_index, before, after)
            if op.op_type == "update_cell":
                return self._op_update_cell(document, op, op_index, before, after)
            if op.op_type == "batch_update":
                return self._op_batch_update(document, op, op_index, before, after)
            if op.op_type == "add_row":
                return self._op_add_row(document, op, op_index, before, after)
            if op.op_type == "delete_row":
                return self._op_delete_row(document, op, op_index, before, after)
            if op.op_type == "move_row":
                return self._op_move_row(document, op, op_index, before, after)
            if op.op_type == "resize_row":
                return self._op_resize_row(document, op, op_index, before, after)
            if op.op_type == "restore_row_order":
                return self._op_restore_row_order(document, op, op_index, before, after)
            if op.op_type == "add_column":
                return self._op_add_column(document, op, op_index, before, after)
            if op.op_type == "delete_column":
                return self._op_delete_column(document, op, op_index, before, after)
            if op.op_type == "move_column":
                return self._op_move_column(document, op, op_index, before, after)
            if op.op_type == "resize_column":
                return self._op_resize_column(document, op, op_index, before, after)
            if op.op_type == "restore_column_order":
                return self._op_restore_column_order(document, op, op_index, before, after)
            if op.op_type == "merge_cells":
                return self._op_merge_cells(document, op, op_index, before, after)
            if op.op_type == "unmerge_cells":
                return self._op_unmerge_cells(document, op, op_index, before, after)
            if op.op_type == "restore_merges":
                return self._op_restore_merges(document, op, op_index, before, after)
            raise OpExecutionError(op.op_type, op_index, "当前 v2 原型不支持该操作")

    def _op_update_cell(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
            before: Diff,
            after: Diff,
        ) -> list[str]:
            if op.target is None:
                raise OpExecutionError(op.op_type, op_index, "update_cell 缺少 target")
            row = _resolve_row(document, op.target)
            op.target = Target(by="id", value=row.id)
            column_key = op.params.get("column_key", "")
            if not column_key:
                raise OpExecutionError(op.op_type, op_index, "缺少 column_key 参数")

            cell_ref = _cell_key(row.id, column_key)
            had_old_value = column_key in row.cells
            old_value = row.cells.get(column_key)

            if cell_ref not in before.cells:
                before.cells[cell_ref] = SnapshotValue(
                    exists=had_old_value,
                    value=old_value,
                )

            new_value = self._normalize_cell_value(
                document,
                column_key,
                op.params.get("value"),
                op_type=op.op_type,
                op_index=op_index,
                value_path="value",
            )
            op.params["value"] = new_value
            self._apply_cell_value(row, column_key, new_value, before, after)
            return [f"cell:{row.id}:{column_key}"]

    def _op_batch_update(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
            before: Diff,
            after: Diff,
        ) -> list[str]:
            updates = op.params.get("updates", [])
            if not isinstance(updates, list) or not updates:
                raise OpExecutionError(op.op_type, op_index, "updates 必须是非空数组")

            write_refs: list[str] = []
            for update_index, update in enumerate(updates):
                if not isinstance(update, dict):
                    raise OpExecutionError(op.op_type, op_index, f"updates[{update_index}] 必须是对象")
                target_data = update.get("target")
                if not isinstance(target_data, dict):
                    raise OpExecutionError(op.op_type, op_index, f"updates[{update_index}] 缺少 target")
                target = Target.from_dict(target_data)
                row = _resolve_row(document, target)
                update["target"] = Target(by="id", value=row.id).to_dict()
                column_key = update.get("column_key", "")
                if not column_key:
                    raise OpExecutionError(op.op_type, op_index, f"updates[{update_index}] 缺少 column_key")

                new_value = self._normalize_cell_value(
                    document,
                    column_key,
                    update.get("value"),
                    op_type=op.op_type,
                    op_index=op_index,
                    value_path=f"updates[{update_index}].value",
                )
                update["value"] = new_value
                self._apply_cell_value(row, column_key, new_value, before, after)
                write_refs.append(f"cell:{row.id}:{column_key}")

            return _dedupe_preserve_order(write_refs)

    def _normalize_resize_value(
            self,
            value: Any,
            *,
            minimum: int,
            maximum: int,
            value_path: str,
            op_type: str,
            op_index: int,
        ) -> int | None:
            if value is None:
                return None
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise OpExecutionError(op_type, op_index, f"{value_path} 必须是整数或 null")
            if not math.isfinite(float(value)) or int(value) != value:
                raise OpExecutionError(op_type, op_index, f"{value_path} 必须是整数或 null")
            normalized = int(value)
            if normalized < minimum or normalized > maximum:
                raise OpExecutionError(
                    op_type,
                    op_index,
                    f"{value_path} 必须介于 {minimum} 和 {maximum} 之间",
                )
            return normalized

    def _op_resize_row(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
            before: Diff,
            after: Diff,
        ) -> list[str]:
            if op.target is None:
                raise OpExecutionError(op.op_type, op_index, "resize_row 缺少 target")
            row = _resolve_row(document, op.target)
            op.target = Target(by="id", value=row.id)
            height_px = self._normalize_resize_value(
                op.params.get("height_px"),
                minimum=_MIN_ROW_HEIGHT_PX,
                maximum=_MAX_ROW_HEIGHT_PX,
                value_path="height_px",
                op_type=op.op_type,
                op_index=op_index,
            )
            if row.id not in before.rows:
                before.rows[row.id] = SnapshotValue(exists=True, value=_row_snapshot(row))

            row_format = deepcopy(row.format) if isinstance(row.format, dict) else {}
            if height_px is None:
                row_format.pop("heightPx", None)
            else:
                row_format["heightPx"] = height_px
            row.format = row_format or None
            op.params["height_px"] = height_px
            after.rows[row.id] = SnapshotValue(exists=True, value=_row_snapshot(row))
            return [f"row:{row.id}"]

    def _op_resize_column(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
            before: Diff,
            after: Diff,
        ) -> list[str]:
            if op.target is None:
                raise OpExecutionError(op.op_type, op_index, "resize_column 缺少 target")
            column = _resolve_column(document, op.target)
            op.target = Target(by="id", value=column.id)
            width_px = self._normalize_resize_value(
                op.params.get("width_px"),
                minimum=_MIN_COLUMN_WIDTH_PX,
                maximum=_MAX_COLUMN_WIDTH_PX,
                value_path="width_px",
                op_type=op.op_type,
                op_index=op_index,
            )
            if column.id not in before.columns:
                before.columns[column.id] = SnapshotValue(exists=True, value=_column_snapshot(column))

            column_format = deepcopy(column.format) if isinstance(column.format, dict) else {}
            if width_px is None:
                column_format.pop("widthPx", None)
            else:
                column_format["widthPx"] = width_px
            column.format = column_format or None
            op.params["width_px"] = width_px
            after.columns[column.id] = SnapshotValue(exists=True, value=_column_snapshot(column))
            return [f"column:{column.id}"]

    def _normalize_merge_region(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
        ) -> tuple[list[str], list[str], list[str]]:
            raw_row_ids = op.params.get("row_ids")
            raw_column_keys = op.params.get("column_keys")
            raw_column_ids = op.params.get("column_ids")
            if not isinstance(raw_row_ids, list) or not raw_row_ids:
                raise OpExecutionError(op.op_type, op_index, "row_ids 必须是非空数组")
            if not isinstance(raw_column_keys, list) and not isinstance(raw_column_ids, list):
                raise OpExecutionError(op.op_type, op_index, "column_keys 必须是非空数组")

            row_ids = [str(row_id) for row_id in raw_row_ids]
            if len(row_ids) != len(set(row_ids)):
                raise OpExecutionError(op.op_type, op_index, "row_ids 不能重复")
            missing_row_ids = [row_id for row_id in row_ids if document.get_row_by_id(row_id) is None]
            if missing_row_ids:
                raise OpExecutionError(op.op_type, op_index, f"行 id 不存在: {missing_row_ids[0]}")

            columns: list[ColumnMeta] = []
            if isinstance(raw_column_keys, list):
                column_keys = [str(column_key) for column_key in raw_column_keys]
                if not column_keys:
                    raise OpExecutionError(op.op_type, op_index, "column_keys 必须是非空数组")
                for column_key in column_keys:
                    column = document.get_column_by_key(column_key)
                    if column is None:
                        raise OpExecutionError(op.op_type, op_index, f"列 key「{column_key}」不存在")
                    columns.append(column)
            else:
                column_ids = [str(column_id) for column_id in raw_column_ids]
                if not column_ids:
                    raise OpExecutionError(op.op_type, op_index, "column_ids 必须是非空数组")
                for column_id in column_ids:
                    column = document.get_column_by_id(column_id)
                    if column is None:
                        raise OpExecutionError(op.op_type, op_index, f"列 id「{column_id}」不存在")
                    columns.append(column)

            column_ids = [column.id for column in columns]
            if len(column_ids) != len(set(column_ids)):
                raise OpExecutionError(op.op_type, op_index, "column_keys 不能重复")

            row_positions = {row.id: index for index, row in enumerate(document.rows)}
            column_positions = {column_id: index for index, column_id in enumerate(document.column_order)}
            row_ids.sort(key=row_positions.__getitem__)
            column_ids.sort(key=column_positions.__getitem__)
            if row_positions[row_ids[-1]] - row_positions[row_ids[0]] + 1 != len(row_ids):
                raise OpExecutionError(op.op_type, op_index, "row_ids 必须引用连续的行")
            if column_positions[column_ids[-1]] - column_positions[column_ids[0]] + 1 != len(column_ids):
                raise OpExecutionError(op.op_type, op_index, "column_keys 必须引用连续的列")
            if len(row_ids) * len(column_ids) < 2:
                raise OpExecutionError(op.op_type, op_index, "合并区域至少需要两个单元格")

            column_keys_by_id = {column.id: column.key for column in document.columns}
            column_keys = [column_keys_by_id[column_id] for column_id in column_ids]
            return row_ids, column_ids, column_keys

    def _merge_id(self, row_ids: list[str], column_ids: list[str]) -> str:
            raw = json.dumps(
                {"rowIds": row_ids, "columnIds": column_ids},
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            return "merge_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]

    def _set_merges_after(self, document: TableDocument, after: Diff) -> None:
            after.merges = SnapshotValue(exists=True, value=deepcopy(document.merges))

    def _normalize_merge_member_order(self, document: TableDocument) -> bool:
            row_positions = {row.id: index for index, row in enumerate(document.rows)}
            column_positions = {column_id: index for index, column_id in enumerate(document.column_order)}
            column_keys_by_id = {column.id: column.key for column in document.columns}
            changed = False
            for merge in document.merges:
                ordered_row_ids = sorted(merge.get("rowIds", []), key=row_positions.__getitem__)
                ordered_column_ids = sorted(merge.get("columnIds", []), key=column_positions.__getitem__)
                ordered_column_keys = [column_keys_by_id[column_id] for column_id in ordered_column_ids]
                if (
                    merge.get("rowIds") != ordered_row_ids
                    or merge.get("columnIds") != ordered_column_ids
                    or merge.get("columnKeys") != ordered_column_keys
                ):
                    merge["rowIds"] = ordered_row_ids
                    merge["columnIds"] = ordered_column_ids
                    merge["columnKeys"] = ordered_column_keys
                    changed = True
            return changed

    def _op_merge_cells(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
            before: Diff,
            after: Diff,
        ) -> list[str]:
            row_ids, column_ids, column_keys = self._normalize_merge_region(document, op, op_index)
            requested_cells = {
                (row_id, column_id)
                for row_id in row_ids
                for column_id in column_ids
            }
            for existing in document.merges:
                existing_cells = {
                    (row_id, column_id)
                    for row_id in existing.get("rowIds", [])
                    for column_id in existing.get("columnIds", [])
                }
                if requested_cells & existing_cells:
                    raise OpExecutionError(
                        op.op_type,
                        op_index,
                        f"合并区域与「{existing.get('id', '')}」重叠",
                    )

            self._capture_merges_before(document, before)
            merge_id = str(op.params.get("merge_id") or self._merge_id(row_ids, column_ids))
            if any(str(item.get("id") or "") == merge_id for item in document.merges):
                raise OpExecutionError(op.op_type, op_index, f"合并区域 id「{merge_id}」已存在")
            merge = {
                "id": merge_id,
                "rowIds": row_ids,
                "columnIds": column_ids,
                "columnKeys": column_keys,
            }
            document.merges.append(merge)
            op.params.clear()
            op.params.update({
                "merge_id": merge_id,
                "row_ids": deepcopy(row_ids),
                "column_keys": deepcopy(column_keys),
            })
            self._set_merges_after(document, after)
            return ["merges", f"merge:{merge_id}"]

    def _op_unmerge_cells(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
            before: Diff,
            after: Diff,
        ) -> list[str]:
            merge_id = str(op.params.get("merge_id") or "")
            target_merge: dict[str, Any] | None = None
            if merge_id:
                target_merge = next(
                    (merge for merge in document.merges if str(merge.get("id") or "") == merge_id),
                    None,
                )
            else:
                row_ids, column_ids, _ = self._normalize_merge_region(document, op, op_index)
                target_merge = next(
                    (
                        merge
                        for merge in document.merges
                        if merge.get("rowIds") == row_ids and merge.get("columnIds") == column_ids
                    ),
                    None,
                )
                if target_merge is not None:
                    merge_id = str(target_merge.get("id") or "")
            if target_merge is None:
                raise OpExecutionError(op.op_type, op_index, "找不到要取消的合并区域")

            self._capture_merges_before(document, before)
            document.merges = [merge for merge in document.merges if merge is not target_merge]
            op.params.clear()
            op.params["merge_id"] = merge_id
            self._set_merges_after(document, after)
            return ["merges", f"merge:{merge_id}"]

    def _op_restore_merges(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
            before: Diff,
            after: Diff,
        ) -> list[str]:
            merges = op.params.get("merges")
            if not isinstance(merges, list):
                raise OpExecutionError(op.op_type, op_index, "merges 必须是数组")
            self._capture_merges_before(document, before)
            document.merges = deepcopy(merges)
            self._set_merges_after(document, after)
            return ["merges"]

    def _apply_cell_value(
            self,
            row: RowData,
            column_key: str,
            new_value: Any,
            before: Diff,
            after: Diff,
        ) -> None:
            cell_ref = _cell_key(row.id, column_key)
            had_old_value = column_key in row.cells
            old_value = row.cells.get(column_key)

            if cell_ref not in before.cells:
                before.cells[cell_ref] = SnapshotValue(
                    exists=had_old_value,
                    value=old_value,
                )

            if new_value is None:
                row.cells.pop(column_key, None)
                after.cells[cell_ref] = SnapshotValue(exists=False, value=None)
            else:
                row.cells[column_key] = new_value
                after.cells[cell_ref] = SnapshotValue(exists=True, value=new_value)

    def _op_add_row(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
            before: Diff,
            after: Diff,
        ) -> list[str]:
            cells = op.params.get("cells", {})
            if not isinstance(cells, dict):
                raise OpExecutionError(op.op_type, op_index, "cells 必须是字典")

            normalized_cells = {
                column_key: self._normalize_cell_value(
                    document,
                    column_key,
                    value,
                    op_type=op.op_type,
                    op_index=op_index,
                    value_path=f"cells.{column_key}",
                )
                for column_key, value in cells.items()
            }

            row_id = str(op.params.get("row_id") or _gen_row_id())
            if document.get_row_by_id(row_id) is not None:
                raise OpExecutionError(op.op_type, op_index, f"行 id「{row_id}」已存在")

            row_format = op.params.get("format")
            if row_format is not None and not isinstance(row_format, dict):
                raise OpExecutionError(op.op_type, op_index, "format 必须是对象或 null")
            new_row = RowData(
                id=row_id,
                cells=deepcopy(normalized_cells),
                format=deepcopy(row_format),
            )
            after_row = _resolve_row_optional(document, self._target_from_raw(op.params.get("after")))
            before_row = _resolve_row_optional(document, self._target_from_raw(op.params.get("before")))
            if after_row is not None or before_row is not None:
                self._capture_row_order_before(document, before)
            if after_row is not None:
                document.rows.insert(document.rows.index(after_row) + 1, new_row)
            elif before_row is not None:
                document.rows.insert(document.rows.index(before_row), new_row)
            else:
                document.rows.append(new_row)
            op.params["row_id"] = new_row.id
            op.params["cells"] = deepcopy(normalized_cells)
            if row_format is not None:
                op.params["format"] = deepcopy(row_format)
            before.rows[new_row.id] = SnapshotValue(exists=False, value=None)
            after.rows[new_row.id] = SnapshotValue(
                exists=True,
                value=_row_snapshot(new_row),
            )
            write_refs = [f"row:{new_row.id}"]
            if before.row_order is not None:
                after.row_order = SnapshotValue(
                    exists=True,
                    value=[row.id for row in document.rows],
                )
                write_refs.insert(0, "row_order")
            return write_refs

    def _op_delete_row(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
            before: Diff,
            after: Diff,
        ) -> list[str]:
            if op.target is None:
                raise OpExecutionError(op.op_type, op_index, "delete_row 缺少 target")

            row = _resolve_row(document, op.target)
            op.target = Target(by="id", value=row.id)
            self._capture_row_order_before(document, before)
            before.rows[row.id] = SnapshotValue(
                exists=True,
                value=_row_snapshot(row),
            )
            after.rows[row.id] = SnapshotValue(exists=False, value=None)
            document.rows = [item for item in document.rows if item.id != row.id]
            after.row_order = SnapshotValue(
                exists=True,
                value=[item.id for item in document.rows],
            )
            write_refs = ["row_order", f"row:{row.id}"]
            if any(row.id in merge.get("rowIds", []) for merge in document.merges):
                self._capture_merges_before(document, before)
                updated_merges: list[dict[str, Any]] = []
                for merge in document.merges:
                    if row.id not in merge.get("rowIds", []):
                        updated_merges.append(merge)
                        continue
                    updated = deepcopy(merge)
                    updated["rowIds"] = [row_id for row_id in updated.get("rowIds", []) if row_id != row.id]
                    if len(updated["rowIds"]) * len(updated.get("columnIds", [])) >= 2:
                        updated_merges.append(updated)
                document.merges = updated_merges
                self._set_merges_after(document, after)
                write_refs.append("merges")
            return write_refs

    def _op_move_row(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
            before: Diff,
            after: Diff,
        ) -> list[str]:
            if op.target is None:
                raise OpExecutionError(op.op_type, op_index, "move_row 缺少 target")

            row = _resolve_row(document, op.target)
            op.target = Target(by="id", value=row.id)
            self._capture_row_order_before(document, before)

            document.rows = [item for item in document.rows if item.id != row.id]
            after_target = _resolve_row_optional(document, self._target_from_raw(op.params.get("after")))
            before_target = _resolve_row_optional(document, self._target_from_raw(op.params.get("before")))

            if after_target is not None:
                insert_index = document.rows.index(after_target) + 1
                document.rows.insert(insert_index, row)
            elif before_target is not None:
                insert_index = document.rows.index(before_target)
                document.rows.insert(insert_index, row)
            else:
                document.rows.append(row)

            if document.merges:
                original_merges = deepcopy(document.merges)
                if self._normalize_merge_member_order(document):
                    if before.merges is None:
                        before.merges = SnapshotValue(exists=True, value=original_merges)
                    self._set_merges_after(document, after)

            after.row_order = SnapshotValue(
                exists=True,
                value=[item.id for item in document.rows],
            )
            return ["row_order", f"row:{row.id}"]

    def _op_restore_row_order(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
            before: Diff,
            after: Diff,
        ) -> list[str]:
            row_ids = op.params.get("row_ids", [])
            if not isinstance(row_ids, list) or not row_ids:
                raise OpExecutionError(op.op_type, op_index, "row_ids 必须是非空数组")

            self._capture_row_order_before(document, before)
            row_map = {row.id: row for row in document.rows}
            current_ids = set(row_map.keys())
            target_ids = set(str(row_id) for row_id in row_ids)
            if current_ids != target_ids:
                raise OpExecutionError(op.op_type, op_index, "row_ids 与当前行集合不一致")

            document.rows = [row_map[str(row_id)] for row_id in row_ids]
            if document.merges:
                original_merges = deepcopy(document.merges)
                if self._normalize_merge_member_order(document):
                    if before.merges is None:
                        before.merges = SnapshotValue(exists=True, value=original_merges)
                    self._set_merges_after(document, after)
            after.row_order = SnapshotValue(
                exists=True,
                value=[item.id for item in document.rows],
            )
            return ["row_order"]

    def _op_add_column(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
            before: Diff,
            after: Diff,
        ) -> list[str]:
            column_spec = op.params.get("column", {})
            if not isinstance(column_spec, dict):
                raise OpExecutionError(op.op_type, op_index, "column 必须是对象")
            if not column_spec.get("key") or not column_spec.get("type"):
                raise OpExecutionError(op.op_type, op_index, "column 必须包含 key 和 type")

            existing_keys = {column.key for column in document.columns}
            if column_spec["key"] in existing_keys:
                raise OpExecutionError(op.op_type, op_index, f"列 key「{column_spec['key']}」已存在")

            column_id = str(column_spec.get("id") or _gen_col_id())
            if document.get_column_by_id(column_id) is not None:
                raise OpExecutionError(op.op_type, op_index, f"列 id「{column_id}」已存在")

            new_column = ColumnMeta(
                id=column_id,
                key=column_spec["key"],
                title=column_spec.get("title", column_spec["key"]),
                type=column_spec["type"],
                format=deepcopy(column_spec.get("format")),
                required=column_spec.get("required"),
                expr=column_spec.get("expr"),
                result_type=column_spec.get("result_type"),
            )
            self._capture_column_order_before(document, before)
            insert_index = len(document.column_order)
            after_column = _resolve_column_optional(document, self._target_from_raw(op.params.get("after")))
            before_column = _resolve_column_optional(document, self._target_from_raw(op.params.get("before")))
            if after_column is not None and after_column.id in document.column_order:
                insert_index = document.column_order.index(after_column.id) + 1
            elif before_column is not None and before_column.id in document.column_order:
                insert_index = document.column_order.index(before_column.id)

            document.columns.append(new_column)
            document.column_order.insert(insert_index, new_column.id)
            merges_to_expand = [
                merge
                for merge in document.merges
                if merge.get("columnIds")
                and min(document.column_order.index(column_id) for column_id in merge["columnIds"])
                < insert_index
                <= max(document.column_order.index(column_id) for column_id in merge["columnIds"])
            ]
            if merges_to_expand:
                self._capture_merges_before(document, before)
                for merge in merges_to_expand:
                    merge["columnIds"] = sorted(
                        [*merge["columnIds"], new_column.id],
                        key=document.column_order.index,
                    )
                    column_keys_by_id = {column.id: column.key for column in document.columns}
                    merge["columnKeys"] = [column_keys_by_id[column_id] for column_id in merge["columnIds"]]
                self._set_merges_after(document, after)
            op.params["column"] = new_column.to_dict()
            before.columns[new_column.id] = SnapshotValue(exists=False, value=None)
            after.columns[new_column.id] = SnapshotValue(exists=True, value=_column_snapshot(new_column))
            after.column_order = SnapshotValue(exists=True, value=deepcopy(document.column_order))
            write_refs = ["column_order", f"column:{new_column.id}"]
            if merges_to_expand:
                write_refs.append("merges")
            return write_refs

    def _op_delete_column(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
            before: Diff,
            after: Diff,
        ) -> list[str]:
            if op.target is None:
                raise OpExecutionError(op.op_type, op_index, "delete_column 缺少 target")
            column = _resolve_column(document, op.target)
            op.target = Target(by="id", value=column.id)
            self._capture_column_order_before(document, before)
            before.columns[column.id] = SnapshotValue(exists=True, value=_column_snapshot(column))

            write_refs = ["column_order", f"column:{column.id}"]
            for row in document.rows:
                cell_ref = _cell_key(row.id, column.key)
                had_old_value = column.key in row.cells
                old_value = row.cells.get(column.key)
                before.cells.setdefault(
                    cell_ref, SnapshotValue(exists=had_old_value, value=old_value),
                )
                if column.key in row.cells:
                    row.cells.pop(column.key, None)
                after.cells[cell_ref] = SnapshotValue(exists=False, value=None)
                write_refs.append(cell_ref)

            document.columns = [item for item in document.columns if item.id != column.id]
            document.column_order = [column_id for column_id in document.column_order if column_id != column.id]
            if any(column.id in merge.get("columnIds", []) for merge in document.merges):
                self._capture_merges_before(document, before)
                updated_merges: list[dict[str, Any]] = []
                for merge in document.merges:
                    if column.id not in merge.get("columnIds", []):
                        updated_merges.append(merge)
                        continue
                    updated = deepcopy(merge)
                    updated["columnIds"] = [
                        column_id for column_id in updated.get("columnIds", []) if column_id != column.id
                    ]
                    updated["columnKeys"] = [
                        column_key for column_key in updated.get("columnKeys", []) if column_key != column.key
                    ]
                    if len(updated.get("rowIds", [])) * len(updated["columnIds"]) >= 2:
                        updated_merges.append(updated)
                document.merges = updated_merges
                self._set_merges_after(document, after)
                write_refs.append("merges")
            after.columns[column.id] = SnapshotValue(exists=False, value=None)
            after.column_order = SnapshotValue(exists=True, value=deepcopy(document.column_order))
            return _dedupe_preserve_order(write_refs)

    def _op_move_column(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
            before: Diff,
            after: Diff,
        ) -> list[str]:
            if op.target is None:
                raise OpExecutionError(op.op_type, op_index, "move_column 缺少 target")
            column = _resolve_column(document, op.target)
            op.target = Target(by="id", value=column.id)
            self._capture_column_order_before(document, before)

            document.column_order = [column_id for column_id in document.column_order if column_id != column.id]
            after_column = _resolve_column_optional(document, self._target_from_raw(op.params.get("after")))
            before_column = _resolve_column_optional(document, self._target_from_raw(op.params.get("before")))
            if after_column is not None and after_column.id in document.column_order:
                insert_index = document.column_order.index(after_column.id) + 1
                document.column_order.insert(insert_index, column.id)
            elif before_column is not None and before_column.id in document.column_order:
                insert_index = document.column_order.index(before_column.id)
                document.column_order.insert(insert_index, column.id)
            else:
                document.column_order.append(column.id)

            if document.merges:
                original_merges = deepcopy(document.merges)
                if self._normalize_merge_member_order(document):
                    if before.merges is None:
                        before.merges = SnapshotValue(exists=True, value=original_merges)
                    self._set_merges_after(document, after)

            after.column_order = SnapshotValue(exists=True, value=deepcopy(document.column_order))
            return ["column_order", f"column:{column.id}"]

    def _op_restore_column_order(
            self,
            document: TableDocument,
            op: Op,
            op_index: int,
            before: Diff,
            after: Diff,
        ) -> list[str]:
            column_ids = op.params.get("column_ids", [])
            if not isinstance(column_ids, list) or not column_ids:
                raise OpExecutionError(op.op_type, op_index, "column_ids 必须是非空数组")
            self._capture_column_order_before(document, before)
            current_ids = set(document.column_order)
            target_ids = set(str(column_id) for column_id in column_ids)
            if current_ids != target_ids:
                raise OpExecutionError(op.op_type, op_index, "column_ids 与当前列集合不一致")
            document.column_order = [str(column_id) for column_id in column_ids]
            if document.merges:
                original_merges = deepcopy(document.merges)
                if self._normalize_merge_member_order(document):
                    if before.merges is None:
                        before.merges = SnapshotValue(exists=True, value=original_merges)
                    self._set_merges_after(document, after)
            after.column_order = SnapshotValue(exists=True, value=deepcopy(document.column_order))
            return ["column_order"]

    def _target_from_raw(self, raw: Any) -> Target | None:
            if isinstance(raw, dict):
                return Target.from_dict(raw)
            return None
