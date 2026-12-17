from __future__ import annotations

from typing import Any


def _column_label(index: int) -> str:
    if index < 0:
        return ""
    result = ""
    value = index
    while True:
        value, remainder = divmod(value, 26)
        result = chr(ord("A") + remainder) + result
        if value == 0:
            break
        value -= 1
    return result


def _display_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _normalize_window(
    *,
    row_count: int,
    col_count: int,
    start_row: int,
    end_row: int,
    start_col: int,
    end_col: int,
) -> tuple[int, int, int, int]:
    safe_start_row = max(0, start_row)
    safe_start_col = max(0, start_col)
    safe_end_row = max(safe_start_row, end_row)
    safe_end_col = max(safe_start_col, end_col)

    if row_count == 0:
        safe_end_row = safe_start_row - 1
    else:
        safe_start_row = min(safe_start_row, row_count - 1)
        safe_end_row = min(safe_end_row, row_count - 1)

    if col_count == 0:
        safe_end_col = safe_start_col - 1
    else:
        safe_start_col = min(safe_start_col, col_count - 1)
        safe_end_col = min(safe_end_col, col_count - 1)

    return safe_start_row, safe_end_row, safe_start_col, safe_end_col


def _build_range(
    *,
    start_row: int,
    end_row: int,
    start_col: int,
    end_col: int,
) -> str:
    if end_row < start_row or end_col < start_col:
        return ""
    start_label = _column_label(start_col) + str(start_row + 1)
    end_label = _column_label(end_col) + str(end_row + 1)
    return f"{start_label}:{end_label}"


def build_preview_summary(
    *,
    table_id: str,
    table: dict[str, Any],
    state: dict[str, Any],
    can_edit: bool,
    total_rows: int | None = None,
) -> dict[str, Any]:
    meta = table.get("meta", {}) if isinstance(table, dict) else {}
    columns = table.get("columns", []) if isinstance(table, dict) else []
    rows = table.get("rows", []) if isinstance(table, dict) else []
    return {
        "tableId": table_id,
        "version": int(table.get("version", state.get("version", 1))),
        "name": str(meta.get("name", "")),
        "description": str(meta.get("description", "")),
        "rowCount": len(rows) if total_rows is None else total_rows,
        "columnCount": len(columns),
        "updatedAt": state.get("updatedAt"),
        "canEdit": can_edit,
    }


def build_preview_window(
    *,
    table_id: str,
    table: dict[str, Any],
    can_edit: bool,
    start_row: int,
    end_row: int,
    start_col: int,
    end_col: int,
    include_raw: bool,
    include_style: bool,
    row_offset: int = 0,
    total_rows: int | None = None,
) -> dict[str, Any]:
    columns = list(table.get("columns", []) or [])
    rows = list(table.get("rows", []) or [])
    column_order = list(table.get("columnOrder", []) or [])
    column_by_id = {str(column.get("id", "")): column for column in columns}

    ordered_columns: list[dict[str, Any]] = []
    for column_id in column_order:
        column = column_by_id.get(str(column_id))
        if column is not None:
            ordered_columns.append(column)
    remaining = [column for column in columns if str(column.get("id", "")) not in column_order]
    ordered_columns.extend(remaining)

    safe_start_row, safe_end_row, safe_start_col, safe_end_col = _normalize_window(
        row_count=len(rows) if total_rows is None else total_rows,
        col_count=len(ordered_columns),
        start_row=start_row,
        end_row=end_row,
        start_col=start_col,
        end_col=end_col,
    )

    visible_columns = (
        ordered_columns[safe_start_col : safe_end_col + 1]
        if safe_end_col >= safe_start_col
        else []
    )
    visible_rows = (
        rows[safe_start_row - row_offset : safe_end_row - row_offset + 1]
        if safe_end_row >= safe_start_row
        else []
    )

    preview_columns: list[dict[str, Any]] = []
    for column in visible_columns:
        column_type = str(column.get("type", "text"))
        readonly = (not can_edit) or column_type == "formula"
        preview_columns.append(
            {
                "columnId": str(column.get("id", "")),
                "columnKey": str(column.get("key", "")),
                "type": column_type,
                "title": str(column.get("title", column.get("key", ""))),
                "readonly": readonly,
            }
        )

    preview_rows: list[dict[str, Any]] = []
    for index, row in enumerate(visible_rows, start=safe_start_row):
        row_cells = row.get("cells", {}) if isinstance(row, dict) else {}
        preview_cells: list[dict[str, Any]] = []
        for column in visible_columns:
            column_type = str(column.get("type", "text"))
            column_id = str(column.get("id", ""))
            column_key = str(column.get("key", ""))
            value = row_cells.get(column_key)
            cell_payload: dict[str, Any] = {
                "columnId": column_id,
                "columnKey": column_key,
                "display": _display_value(value),
                "readonly": (not can_edit) or column_type == "formula",
            }
            if include_raw:
                cell_payload["raw"] = value
            if include_style:
                row_format = row.get("format") or {}
                override = (row_format.get("cellFormats") or {}).get(column_key) or {}
                cell_payload["style"] = {**(column.get("format") or {}), **override}
            preview_cells.append(cell_payload)

        preview_rows.append(
            {
                "rowId": str(row.get("id", "")),
                "index": index,
                "cells": preview_cells,
            }
        )

    return {
        "tableId": table_id,
        "version": int(table.get("version", 1)),
        "range": _build_range(
            start_row=safe_start_row,
            end_row=safe_end_row,
            start_col=safe_start_col,
            end_col=safe_end_col,
        ),
        "window": {
            "startRow": safe_start_row,
            "endRow": safe_end_row,
            "startCol": safe_start_col,
            "endCol": safe_end_col,
        },
        "columns": preview_columns,
        "rows": preview_rows,
    }


def build_preview_tx(
    *,
    table_id: str,
    current_table: dict[str, Any],
    result_table: dict[str, Any],
    tx: dict[str, Any],
    applied_tx: dict[str, Any],
    can_edit: bool,
) -> dict[str, Any]:
    before = applied_tx.get("before", {}) if isinstance(applied_tx, dict) else {}
    after = applied_tx.get("after", {}) if isinstance(applied_tx, dict) else {}
    before_cells = before.get("cells", {}) if isinstance(before, dict) else {}
    after_cells = after.get("cells", {}) if isinstance(after, dict) else {}
    before_rows = before.get("rows", {}) if isinstance(before, dict) else {}
    after_rows = after.get("rows", {}) if isinstance(after, dict) else {}
    before_columns = before.get("columns", {}) if isinstance(before, dict) else {}
    after_columns = after.get("columns", {}) if isinstance(after, dict) else {}
    before_merges_snapshot = before.get("merges") if isinstance(before, dict) else None
    after_merges_snapshot = after.get("merges") if isinstance(after, dict) else None

    changes: list[dict[str, Any]] = []

    for cell_ref in sorted(set(before_cells.keys()) | set(after_cells.keys())):
        row_id, column_key = cell_ref.split(":", 1)
        before_snapshot = before_cells.get(cell_ref, {})
        after_snapshot = after_cells.get(cell_ref, {})
        before_value = before_snapshot.get("value")
        after_value = after_snapshot.get("value")
        before_exists = bool(before_snapshot.get("exists", False))
        after_exists = bool(after_snapshot.get("exists", False))
        if (
            before_exists == after_exists
            and before_value == after_value
        ):
            continue
        changes.append(
            {
                "type": "cell",
                "ref": cell_ref,
                "rowId": row_id,
                "columnKey": column_key,
                "before": _display_value(before_value),
                "after": _display_value(after_value),
                "beforeRaw": before_value,
                "afterRaw": after_value,
                "beforeExists": before_exists,
                "afterExists": after_exists,
            }
        )

    for row_id in sorted(set(before_rows.keys()) | set(after_rows.keys())):
        before_snapshot = before_rows.get(row_id, {})
        after_snapshot = after_rows.get(row_id, {})
        before_value = before_snapshot.get("value", {}) if isinstance(before_snapshot, dict) else {}
        after_value = after_snapshot.get("value", {}) if isinstance(after_snapshot, dict) else {}
        if not isinstance(before_value, dict):
            before_value = {}
        if not isinstance(after_value, dict):
            after_value = {}
        before_exists = bool(before_snapshot.get("exists", False))
        after_exists = bool(after_snapshot.get("exists", False))
        if before_exists == after_exists and before_value == after_value:
            continue
        if before_exists == after_exists:
            before_format = before_value.get("format") if isinstance(before_value.get("format"), dict) else {}
            after_format = after_value.get("format") if isinstance(after_value.get("format"), dict) else {}
            before_cells = before_format.get("cellFormats") or {}
            after_cells = after_format.get("cellFormats") or {}
            for key in sorted(set(before_cells) | set(after_cells)):
                if before_cells.get(key) != after_cells.get(key):
                    changes.append({"type": "cell_format", "rowId": row_id, "columnKey": key,
                                    "before": before_cells.get(key), "after": after_cells.get(key)})
            before_height = before_format.get("heightPx")
            after_height = after_format.get("heightPx")
            if before_height != after_height:
                changes.append(
                    {
                        "type": "row_resize",
                        "rowId": row_id,
                        "before": before_height,
                        "after": after_height,
                    }
                )
            continue
        changes.append(
            {
                "type": "row",
                "rowId": row_id,
                "beforeExists": before_exists,
                "afterExists": after_exists,
            }
        )

    for column_id in sorted(set(before_columns.keys()) | set(after_columns.keys())):
        before_snapshot = before_columns.get(column_id, {})
        after_snapshot = after_columns.get(column_id, {})
        before_value = before_snapshot.get("value", {}) if isinstance(before_snapshot, dict) else {}
        after_value = after_snapshot.get("value", {}) if isinstance(after_snapshot, dict) else {}
        if not isinstance(before_value, dict):
            before_value = {}
        if not isinstance(after_value, dict):
            after_value = {}
        before_exists = bool(before_snapshot.get("exists", False))
        after_exists = bool(after_snapshot.get("exists", False))
        if before_exists == after_exists and before_value == after_value:
            continue
        before_format = before_value.get("format") if isinstance(before_value.get("format"), dict) else {}
        after_format = after_value.get("format") if isinstance(after_value.get("format"), dict) else {}
        if before_exists == after_exists and before_value.get("title") != after_value.get("title"):
            changes.append({"type": "column_rename", "columnId": column_id,
                            "columnKey": before_value.get("key"),
                            "before": before_value.get("title"), "after": after_value.get("title")})
            continue
        before_width = before_format.get("widthPx")
        after_width = after_format.get("widthPx")
        if before_exists == after_exists and before_width != after_width:
            changes.append(
                {
                    "type": "column_resize",
                    "columnId": column_id,
                    "columnKey": before_value.get("key") or after_value.get("key") or "",
                    "title": before_value.get("title") or after_value.get("title") or "",
                    "before": before_width,
                    "after": after_width,
                }
            )
            continue
        changes.append(
            {
                "type": "column",
                "columnId": column_id,
                "columnKey": before_value.get("key") or after_value.get("key") or "",
                "title": before_value.get("title") or after_value.get("title") or "",
                "beforeExists": before_exists,
                "afterExists": after_exists,
            }
        )

    before_row_order = before.get("row_order") if isinstance(before, dict) else None
    after_row_order = after.get("row_order") if isinstance(after, dict) else None
    before_row_order_value = (before_row_order or {}).get("value", [])
    after_row_order_value = (after_row_order or {}).get("value", [])
    if before_row_order_value != after_row_order_value:
        changes.append(
            {
                "type": "row_order",
                "before": before_row_order_value,
                "after": after_row_order_value,
            }
        )

    before_column_order = before.get("column_order") if isinstance(before, dict) else None
    after_column_order = after.get("column_order") if isinstance(after, dict) else None
    before_column_order_value = (before_column_order or {}).get("value", [])
    after_column_order_value = (after_column_order or {}).get("value", [])
    if before_column_order_value != after_column_order_value:
        changes.append(
            {
                "type": "column_order",
                "before": before_column_order_value,
                "after": after_column_order_value,
            }
        )

    before_merges = (before_merges_snapshot or {}).get("value", [])
    after_merges = (after_merges_snapshot or {}).get("value", [])
    if not isinstance(before_merges, list):
        before_merges = []
    if not isinstance(after_merges, list):
        after_merges = []
    before_merges_by_id = {
        str(item.get("id")): item
        for item in before_merges
        if isinstance(item, dict) and item.get("id")
    }
    after_merges_by_id = {
        str(item.get("id")): item
        for item in after_merges
        if isinstance(item, dict) and item.get("id")
    }
    for merge_id in sorted(set(before_merges_by_id) | set(after_merges_by_id)):
        before_merge = before_merges_by_id.get(merge_id)
        after_merge = after_merges_by_id.get(merge_id)
        if before_merge == after_merge:
            continue
        changes.append(
            {
                "type": "merge",
                "mergeId": merge_id,
                "beforeExists": before_merge is not None,
                "afterExists": after_merge is not None,
                "before": before_merge,
                "after": after_merge,
            }
        )

    result_summary = build_preview_summary(
        table_id=table_id,
        table=result_table,
        state={"version": result_table.get("version"), "updatedAt": None},
        can_edit=can_edit,
    )
    result_window = build_preview_window(
        table_id=table_id,
        table=result_table,
        can_edit=can_edit,
        start_row=0,
        end_row=19,
        start_col=0,
        end_col=7,
        include_raw=True,
        include_style=False,
    )

    return {
        "tableId": table_id,
        "baseVersion": int(tx.get("base_version", current_table.get("version", 1))),
        "currentVersion": int(current_table.get("version", 1)),
        "nextVersion": int(result_table.get("version", current_table.get("version", 1))),
        "canApply": bool(changes),
        "readSet": list(tx.get("read_set", []) or []),
        "writeSet": list(tx.get("write_set", []) or []),
        "transaction": tx,
        "appliedTx": applied_tx,
        "changeSummary": {
            "cellCount": len({(item.get("rowId"), item.get("columnKey")) for item in changes if item.get("type") in {"cell", "cell_format"}}),
            "affectedRowCount": len(
                {
                    item.get("rowId")
                    for item in changes
                    if item.get("type") in {"cell", "cell_format", "row", "row_resize"} and item.get("rowId")
                }
            ),
            "rowCount": len([item for item in changes if item.get("type") == "row"]),
            "columnCount": len([item for item in changes if item.get("type") in {"column", "column_rename"}]),
            "mergeCount": len([item for item in changes if item.get("type") == "merge"]),
            "hasRowOrderChange": any(item.get("type") == "row_order" for item in changes),
            "hasColumnOrderChange": any(item.get("type") == "column_order" for item in changes),
        },
        "changes": changes,
        "resultSummary": result_summary,
        "resultWindow": result_window,
    }
