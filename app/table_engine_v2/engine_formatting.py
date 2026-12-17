"""Validated human-facing cell formatting and column titles."""
from copy import deepcopy
import re

from app.table_engine_v2.engine_helpers import _column_snapshot, _row_snapshot, _resolve_column, _resolve_row
from app.table_engine_v2.errors import OpExecutionError
from app.table_engine_v2.tx import SnapshotValue, Target


FONT_FAMILIES = {"Arial", "Calibri", "Times New Roman", "Courier New", "Verdana", "Georgia", "Microsoft YaHei", "SimSun", "SimHei", "sans-serif", "serif", "monospace"}
ENUMS = {
    "fontWeight": {"bold", "normal"}, "fontStyle": {"italic", "normal"},
    "fontFamily": FONT_FAMILIES, "horizontalAlign": {"left", "center", "right"},
    "verticalAlign": {"top", "middle", "bottom"},
    "numberFormat": {"general", "0", "0.00", "#,##0.00", "0.00%", "yyyy-mm-dd"},
}


def validate_format(value, op_index):
    def fail():
        raise OpExecutionError("format_cells", op_index, "format 包含不支持的属性或无效格式值")
    def color(item):
        return isinstance(item, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", item)
    if value is None:
        return
    if not isinstance(value, dict):
        fail()
    for key, item in value.items():
        if key not in {*ENUMS, "fontSizePx", "textColor", "backgroundColor", "wrapText", "textDecoration", "border"}:
            fail()
        if item is None:
            continue
        if key in ENUMS:
            if not isinstance(item, str) or item not in ENUMS[key]:
                fail()
        elif key == "fontSizePx":
            if type(item) not in (int, float) or not 8 <= item <= 48:
                fail()
        elif key in {"textColor", "backgroundColor"}:
            if not color(item):
                fail()
        elif key == "wrapText":
            if not isinstance(item, bool):
                fail()
        elif key == "textDecoration":
            if not isinstance(item, list) or any(x not in ("underline", "line-through") for x in item):
                fail()
        elif key == "border":
            if not isinstance(item, dict) or set(item) - {"top", "right", "bottom", "left"}:
                fail()
            for edge in item.values():
                if not isinstance(edge, dict) or set(edge) != {"style", "widthPx", "color"}:
                    fail()
                if edge["style"] != "solid" or type(edge["widthPx"]) is not int or edge["widthPx"] != 1 or not color(edge["color"]):
                    fail()


class TableFormattingMixin:
    def _op_format_cells(self, document, op, op_index, before, after):
        cells = op.params.get("cells")
        if not isinstance(cells, list) or not cells:
            raise OpExecutionError(op.op_type, op_index, "cells 必须是非空数组")
        restoring = op.op_type == "restore_cell_formats"
        if not restoring:
            if "format" not in op.params:
                raise OpExecutionError(op.op_type, op_index, "缺少 format")
            validate_format(op.params["format"], op_index)
        targets = []
        for cell in cells:
            if not isinstance(cell, dict) or not isinstance(cell.get("row_id"), str) or not isinstance(cell.get("column_key"), str):
                raise OpExecutionError(op.op_type, op_index, "cells 必须包含 row_id 和 column_key")
            row = _resolve_row(document, Target(by="id", value=cell["row_id"]))
            key = cell["column_key"]
            if document.get_column_by_key(key) is None:
                raise OpExecutionError(op.op_type, op_index, f"列 key 不存在: {key}")
            targets.append((row, key, cell))
        refs = []
        for row, key, cell in targets:
            before.rows.setdefault(row.id, SnapshotValue(exists=True, value=_row_snapshot(row)))
            row_format = deepcopy(row.format) if isinstance(row.format, dict) else {}
            formats = deepcopy(row_format.get("cellFormats") or {})
            patch = cell.get("format") if restoring else op.params["format"]
            if patch is None:
                formats.pop(key, None)
            elif restoring:
                formats[key] = deepcopy(patch)
            else:
                current = deepcopy(formats.get(key) or {})
                for prop, value in patch.items():
                    if value is None:
                        current.pop(prop, None)
                    else:
                        current[prop] = deepcopy(value)
                if current:
                    formats[key] = current
                else:
                    formats.pop(key, None)
            if formats:
                row_format["cellFormats"] = formats
            else:
                row_format.pop("cellFormats", None)
            row.format = row_format or None
            after.rows[row.id] = SnapshotValue(exists=True, value=_row_snapshot(row))
            if f"row:{row.id}" not in refs:
                refs.append(f"row:{row.id}")
        return refs

    def _op_rename_column(self, document, op, op_index, before, after):
        title = op.params.get("title")
        if op.target is None or not isinstance(title, str) or not title.strip() or len(title) > 255:
            raise OpExecutionError(op.op_type, op_index, "rename_column 需要 target 和 1–255 字符的 title")
        column = _resolve_column(document, op.target)
        op.target = Target(by="id", value=column.id)
        before.columns.setdefault(column.id, SnapshotValue(exists=True, value=_column_snapshot(column)))
        column.title = title.strip()
        op.params["title"] = column.title
        after.columns[column.id] = SnapshotValue(exists=True, value=_column_snapshot(column))
        return [f"column:{column.id}"]
