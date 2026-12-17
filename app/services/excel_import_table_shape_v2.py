from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from app.services.excel_import_contracts_v2 import ExcelImportError


def is_empty(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def normalize_scalar(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def coerce_value_for_column_type(value: Any, column_type: str) -> tuple[Any, bool]:
    if column_type == "text":
        return str(normalize_scalar(value)), True
    if column_type == "number":
        if isinstance(value, bool):
            return value, False
        if isinstance(value, (int, float)):
            return value, True
        if isinstance(value, str):
            stripped = value.strip().replace(",", "")
            try:
                return float(stripped) if "." in stripped else int(stripped), True
            except ValueError:
                return value, False
        return value, False
    if column_type == "boolean":
        if isinstance(value, bool):
            return value, True
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if value in (0, 1):
                return bool(value), True
            return value, False
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"true", "yes", "y", "1"}:
                return True, True
            if normalized in {"false", "no", "n", "0"}:
                return False, True
        return value, False
    if column_type == "date":
        if isinstance(value, datetime):
            return value.date().isoformat(), True
        if isinstance(value, date):
            return value.isoformat(), True
        if isinstance(value, str):
            stripped = value.strip()
            for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y"):
                try:
                    return datetime.strptime(stripped, fmt).date().isoformat(), True
                except ValueError:
                    continue
            try:
                return datetime.fromisoformat(stripped).date().isoformat(), True
            except ValueError:
                return value, False
        return value, False
    return normalize_scalar(value), True


def conversion_failure_summary(conversion_failures: list[dict[str, Any]]) -> dict[str, Any]:
    by_type: dict[str, int] = {}
    by_column: dict[str, int] = {}
    by_excel_column: dict[str, int] = {}
    by_excel_row: dict[int, int] = {}
    for failure in conversion_failures:
        target_type = str(failure.get("type") or "unknown")
        by_type[target_type] = by_type.get(target_type, 0) + 1
        column_key = str(failure.get("column") or "unknown")
        by_column[column_key] = by_column.get(column_key, 0) + 1
        cell = str(failure.get("cell") or "")
        match = re.match(r"^([A-Z]+)(\d+)$", cell)
        if match:
            excel_column = match.group(1)
            by_excel_column[excel_column] = by_excel_column.get(excel_column, 0) + 1
            excel_row = int(match.group(2))
            by_excel_row[excel_row] = by_excel_row.get(excel_row, 0) + 1
    return {
        "total": len(conversion_failures),
        "byType": dict(sorted(by_type.items())),
        "byColumn": dict(sorted(by_column.items())),
        "byExcelColumn": dict(sorted(by_excel_column.items())),
        "affectedRowCount": len(by_excel_row),
        "maxFailuresPerRow": max(by_excel_row.values(), default=0),
        "sampleRows": sorted(by_excel_row)[:20],
    }


def column_title(value: Any, index: int) -> str:
    title = str(value).strip() if value is not None else ""
    return title or f"Column {index + 1}"


def column_key(title: str, index: int, used: set[str]) -> str:
    key = re.sub(r"[^0-9a-zA-Z_]+", "_", title.strip().lower()).strip("_")
    if not key or key[0].isdigit():
        key = f"column_{index + 1}"
    base = key
    suffix = 2
    while key in used:
        key = f"{base}_{suffix}"
        suffix += 1
    used.add(key)
    return key


def infer_column_type(values: list[Any]) -> str:
    non_empty = [value for value in values if not is_empty(value)]
    if not non_empty:
        return "text"
    if all(isinstance(value, bool) for value in non_empty):
        return "boolean"
    if all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in non_empty):
        return "number"
    if all(isinstance(value, (date, datetime)) for value in non_empty):
        return "date"
    return "text"


def find_used_bounds(rows: list[list[Any]]) -> tuple[int, int, int, int] | None:
    min_row: int | None = None
    max_row: int | None = None
    min_col: int | None = None
    max_col: int | None = None
    for row_index, row in enumerate(rows):
        for col_index, value in enumerate(row):
            if is_empty(value):
                continue
            min_row = row_index if min_row is None else min(min_row, row_index)
            max_row = row_index if max_row is None else max(max_row, row_index)
            min_col = col_index if min_col is None else min(min_col, col_index)
            max_col = col_index if max_col is None else max(max_col, col_index)
    if min_row is None or max_row is None or min_col is None or max_col is None:
        return None
    return min_row, max_row, min_col, max_col

def slice_row_range(row: list[Any], min_col: int, max_col: int) -> list[Any]:
    width = max_col - min_col + 1
    values = row[min_col : max_col + 1]
    if len(values) < width:
        values.extend([None] * (width - len(values)))
    return values


def detect_header_index(rows: list[list[Any]], min_row: int, max_row: int, min_col: int, max_col: int) -> int:
    column_count = max_col - min_col + 1
    if column_count <= 1:
        return min_row

    first_non_empty_row: int | None = None
    for row_index in range(min_row, max_row + 1):
        row_values = slice_row_range(rows[row_index], min_col, max_col) if row_index < len(rows) else []
        non_empty_values = [value for value in row_values if not is_empty(value)]
        non_empty_count = len(non_empty_values)
        if non_empty_count == 0:
            continue
        if first_non_empty_row is None:
            first_non_empty_row = row_index
            if non_empty_count >= 2:
                return row_index
            continue
        if non_empty_count >= 2 and all(isinstance(value, str) for value in non_empty_values):
            return row_index

    return first_non_empty_row if first_non_empty_row is not None else min_row


def apply_manual_bounds(
    auto_bounds: tuple[int, int, int, int],
    rows: list[list[Any]],
    *,
    start_row: int | None,
    end_row: int | None,
    start_col: int | None,
    end_col: int | None,
) -> tuple[int, int, int, int]:
    auto_min_row, auto_max_row, auto_min_col, auto_max_col = auto_bounds
    min_row = start_row - 1 if start_row is not None else auto_min_row
    max_row = end_row - 1 if end_row is not None else auto_max_row
    min_col = start_col - 1 if start_col is not None else auto_min_col
    max_col = end_col - 1 if end_col is not None else auto_max_col

    sheet_row_count = len(rows)
    sheet_col_count = max((len(row) for row in rows), default=0)
    if min_row < 0 or max_row < 0 or min_col < 0 or max_col < 0:
        raise ExcelImportError("invalid_range", "导入范围必须从第 1 行第 1 列开始")
    if min_row > max_row or min_col > max_col:
        raise ExcelImportError("invalid_range", "导入范围起点不能大于终点")
    if max_row >= sheet_row_count or max_col >= sheet_col_count:
        raise ExcelImportError(
            "invalid_range",
            "导入范围超出当前 sheet 的有效区域",
            detail={
                "maxRow": sheet_row_count,
                "maxCol": sheet_col_count,
            },
        )
    return min_row, max_row, min_col, max_col
