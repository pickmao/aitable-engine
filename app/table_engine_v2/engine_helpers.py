from __future__ import annotations

import uuid
from copy import deepcopy
from typing import Any

from app.table_engine.schema import ColumnMeta, RowData, TableDocument
from app.table_engine_v2.errors import ResolveTargetError
from app.table_engine_v2.tx import Target


def _cell_key(row_id: str, column_key: str) -> str:
    return f"{row_id}:{column_key}"

def _dedupe_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result

def _row_snapshot(row: RowData) -> dict[str, Any]:
    return deepcopy(row.to_dict())

def _column_snapshot(column: ColumnMeta) -> dict[str, Any]:
    return column.to_dict()

def _gen_row_id() -> str:
    return f"row_{uuid.uuid4().hex[:8]}"

def _gen_col_id() -> str:
    return f"col_{uuid.uuid4().hex[:8]}"

def _resolve_reverse_row_ref(target: Target) -> str:
    if target.by != "id":
        raise ValueError("reverse transaction 当前只支持基于 row id 的稳定定位")
    return str(target.value)

def _resolve_reverse_column_ref(target: Target) -> str:
    if target.by != "id":
        raise ValueError("reverse transaction 当前只支持基于 column id 的稳定定位")
    return str(target.value)

def _resolve_row(document: TableDocument, target: Target) -> RowData:
    if target.by == "id":
        row = document.get_row_by_id(str(target.value))
        if row is None:
            raise ResolveTargetError("row", target.by, target.value)
        return row

    if target.by == "index":
        try:
            return document.rows[int(target.value)]
        except (IndexError, ValueError, TypeError):
            raise ResolveTargetError("row", target.by, target.value) from None

    raise ResolveTargetError("row", target.by, target.value)

def _resolve_column(document: TableDocument, target: Target) -> ColumnMeta:
    if target.by == "id":
        column = document.get_column_by_id(str(target.value))
        if column is None:
            raise ResolveTargetError("column", target.by, target.value)
        return column

    if target.by == "index":
        ordered = document.get_ordered_columns()
        try:
            return ordered[int(target.value)]
        except (IndexError, ValueError, TypeError):
            raise ResolveTargetError("column", target.by, target.value) from None

    raise ResolveTargetError("column", target.by, target.value)

def _resolve_row_optional(document: TableDocument, target: Target | None) -> RowData | None:
    if target is None:
        return None
    try:
        return _resolve_row(document, target)
    except ResolveTargetError:
        return None

def _resolve_column_optional(document: TableDocument, target: Target | None) -> ColumnMeta | None:
    if target is None:
        return None
    try:
        return _resolve_column(document, target)
    except ResolveTargetError:
        return None
