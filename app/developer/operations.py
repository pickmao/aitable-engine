"""Restricted public workbench operations; execution stays in the table engine."""
from __future__ import annotations

from copy import deepcopy
import json

from app.developer.errors import DeveloperError
from app.table_engine_v2.engine_formatting import validate_format
from app.table_engine_v2.errors import OpExecutionError


MAX_AFFECTED_CELLS = 10000
MAX_PAYLOAD_BYTES = 8 * 1024 * 1024
OP_KEYS = {
    "update_cell": {"op", "target", "column_key", "value"},
    "batch_update": {"op", "updates"},
    "add_row": {"op", "row_id", "cells", "before", "after", "format"},
    "delete_row": {"op", "target"},
    "move_row": {"op", "target", "before", "after"},
    "resize_row": {"op", "target", "height_px"},
    "add_column": {"op", "column", "before", "after"},
    "delete_column": {"op", "target"},
    "move_column": {"op", "target", "before", "after"},
    "resize_column": {"op", "target", "width_px"},
    "rename_column": {"op", "target", "title"},
    "format_cells": {"op", "cells", "format"},
    "merge_cells": {"op", "row_ids", "column_keys", "column_ids", "merge_id"},
    "unmerge_cells": {"op", "row_ids", "column_keys", "column_ids", "merge_id"},
}
COLUMN_KEYS = {"id", "key", "title", "type", "format", "required", "expr", "result_type"}


def invalid(message):
    raise DeveloperError("invalid_input", message)


def name(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        invalid(f"{label} must be a non-empty string of at most 200 characters.")
    return value


def object_keys(value, allowed, label):
    if not isinstance(value, dict) or set(value) - allowed:
        invalid(f"{label} has unsupported fields or is not an object.")


def id_target(value, known, label):
    object_keys(value, {"by", "value"}, label)
    if value.get("by") != "id":
        invalid(f"{label} must use a stable ID target.")
    result = name(value.get("value"), label)
    if result not in known:
        invalid(f"{label} references an unknown ID.")
    return result


def nonempty_list(value, label):
    if not isinstance(value, list) or not value:
        invalid(f"{label} must be a non-empty array.")
    return value


def safe_row_format(value, columns, index):
    if value is None:
        return
    object_keys(value, {"heightPx", "cellFormats"}, "row format")
    if "heightPx" in value and (type(value["heightPx"]) is not int or not 32 <= value["heightPx"] <= 320):
        invalid("Row height must be an integer between 32 and 320.")
    if "cellFormats" in value:
        formats = value["cellFormats"]
        if not isinstance(formats, dict) or set(formats) - {item["key"] for item in columns.values()}:
            invalid("Row cellFormats reference unknown columns.")
        try:
            for item in formats.values():
                validate_format(item, index)
        except OpExecutionError as exc:
            raise DeveloperError("invalid_input", "Invalid row cell format.") from exc


def validate_operations(operations, table):
    """Check public shape, identity, formula protection and cost before dry-run.

    The engine remains authoritative for types, merge geometry, formulas and
    final table validity. Sequential identity tracking permits adding a row or
    column and editing it in the same atomic proposal.
    """
    if not isinstance(operations, list) or not 1 <= len(operations) <= 1000:
        invalid("operations must contain 1 to 1000 operations.")
    try:
        encoded = json.dumps(operations, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:
        raise DeveloperError("invalid_input", "Operations must contain finite JSON data.") from exc
    if len(encoded) > MAX_PAYLOAD_BYTES:
        raise DeveloperError("budget_exceeded", "Operations exceed the 8 MiB payload limit.")
    rows = {item["id"] for item in table.get("rows", [])}
    columns = {item["id"]: deepcopy(item) for item in table.get("columns", [])}
    cost = 0

    def writable(key):
        column = next((item for item in columns.values() if item.get("key") == key), None)
        if column is None:
            invalid("Operation references an unknown column key.")
        if column.get("expr") or column.get("type") == "formula":
            invalid("Formula columns cannot receive cell values.")

    for index, op in enumerate(operations):
        if not isinstance(op, dict) or not isinstance(op.get("op"), str) or op["op"] not in OP_KEYS:
            invalid("Unsupported workbench operation.")
        kind = op["op"]
        object_keys(op, OP_KEYS[kind], kind)
        if "before" in op and "after" in op:
            invalid("Use only one insertion anchor: before or after.")
        if kind in {"add_row", "move_row", "add_column", "move_column"}:
            for anchor in ("before", "after"):
                if anchor in op:
                    id_target(op[anchor], rows if kind.endswith("row") else columns, anchor)
        if "target" in OP_KEYS[kind]:
            id_target(op.get("target"), rows if kind in {"update_cell", "delete_row", "move_row", "resize_row"} else columns, "target")
        if kind == "update_cell":
            writable(name(op.get("column_key"), "column_key"))
            if "value" not in op:
                invalid("update_cell requires value (null clears the cell).")
            cost += 1
        elif kind == "batch_update":
            for update in nonempty_list(op.get("updates"), "updates"):
                object_keys(update, {"target", "column_key", "value"}, "update")
                id_target(update.get("target"), rows, "update.target")
                writable(name(update.get("column_key"), "column_key"))
                if "value" not in update:
                    invalid("Each update requires value.")
                cost += 1
        elif kind == "add_row":
            row_id = name(op.get("row_id"), "row_id")
            if ":" in row_id or row_id in rows:
                invalid("row_id must be unique and cannot contain ':'.")
            cells = op.get("cells", {})
            if not isinstance(cells, dict):
                invalid("cells must be an object.")
            for key in cells:
                writable(name(key, "column key"))
            safe_row_format(op.get("format"), columns, index)
            rows.add(row_id)
            cost += max(1, len(columns))
        elif kind == "add_column":
            column = op.get("column")
            object_keys(column, COLUMN_KEYS, "column")
            column_id, key = name(column.get("id"), "column.id"), name(column.get("key"), "column.key")
            if column_id in columns or key in {item["key"] for item in columns.values()}:
                invalid("Column ID and key must be unique.")
            if not isinstance(column.get("type"), str) or column["type"] not in {"text", "number", "boolean", "date", "formula", "select"}:
                invalid("Unsupported column type.")
            if "title" in column and (not isinstance(column["title"], str) or not 1 <= len(column["title"].strip()) <= 255):
                invalid("Column title must contain 1 to 255 characters.")
            if "required" in column and not isinstance(column["required"], bool):
                invalid("Column required must be boolean.")
            if "expr" in column and (not isinstance(column["expr"], str) or len(column["expr"]) > 4000):
                invalid("Column expression must be a string of at most 4000 characters.")
            if "result_type" in column and (not isinstance(column["result_type"], str) or column["result_type"] not in {"text", "number", "boolean", "date"}):
                invalid("Unsupported formula result type.")
            if "format" in column:
                column_format = deepcopy(column["format"])
                if isinstance(column_format, dict) and "widthPx" in column_format:
                    width = column_format.pop("widthPx")
                    if type(width) is not int or not 80 <= width <= 640:
                        invalid("Column width must be an integer between 80 and 640.")
                try:
                    validate_format(column_format, index)
                except OpExecutionError as exc:
                    raise DeveloperError("invalid_input", "Invalid column format.") from exc
            columns[column_id] = column
            cost += max(1, len(rows))
        elif kind == "delete_row":
            rows.remove(op["target"]["value"])
            cost += max(1, len(columns))
        elif kind == "delete_column":
            columns.pop(op["target"]["value"])
            if not columns:
                invalid("A table must retain at least one column.")
            cost += max(1, len(rows))
        elif kind in {"move_row", "move_column"}:
            if any(op.get(anchor, {}).get("value") == op["target"]["value"] for anchor in ("before", "after")):
                invalid("An item cannot be its own insertion anchor.")
            cost += max(1, len(columns) if kind == "move_row" else len(rows))
        elif kind == "format_cells":
            keys = {item["key"] for item in columns.values()}
            for cell in nonempty_list(op.get("cells"), "cells"):
                object_keys(cell, {"row_id", "column_key"}, "format cell")
                if name(cell.get("row_id"), "row_id") not in rows or name(cell.get("column_key"), "column_key") not in keys:
                    invalid("Formatting references an unknown row or column.")
                cost += 1
            if "format" not in op:
                invalid("format_cells requires format.")
            try:
                validate_format(op["format"], index)
            except OpExecutionError as exc:
                raise DeveloperError("invalid_input", "Invalid cell format.") from exc
        elif kind in {"merge_cells", "unmerge_cells"}:
            if "merge_id" in op:
                name(op["merge_id"], "merge_id")
            if kind == "unmerge_cells" and op.get("merge_id"):
                if set(op) - {"op", "merge_id"}:
                    invalid("Unmerge by merge_id cannot also specify a region.")
                merge = next((item for item in table.get("merges", []) if item.get("id") == op["merge_id"]), None)
                cost += len(merge.get("rowIds", [])) * len(merge.get("columnIds", [])) if merge else 1
            else:
                selected_rows = nonempty_list(op.get("row_ids"), "row_ids")
                if ("column_keys" in op) == ("column_ids" in op):
                    invalid("Merge regions require exactly one of column_keys or column_ids.")
                selected_columns = nonempty_list(op.get("column_keys", op.get("column_ids")), "columns")
                valid_columns = {item["key"] for item in columns.values()} if "column_keys" in op else set(columns)
                if any(not isinstance(item, str) or item not in rows for item in selected_rows) or any(not isinstance(item, str) or item not in valid_columns for item in selected_columns):
                    invalid("Merge region references unknown rows or columns.")
                cost += len(selected_rows) * len(selected_columns)
        else:
            if kind in {"resize_row", "resize_column"} and ("height_px" if kind == "resize_row" else "width_px") not in op:
                invalid("Resize requires an explicit dimension (null resets it).")
            cost += 1
        if len(rows) > 10000 or len(columns) > 50 or cost > MAX_AFFECTED_CELLS:
            raise DeveloperError("budget_exceeded", "Proposal exceeds 10000 affected cells, 10000 rows or 50 columns.")
    return deepcopy(operations)
