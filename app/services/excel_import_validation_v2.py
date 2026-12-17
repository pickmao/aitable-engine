from __future__ import annotations

import json
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

from app.services.excel_import_contracts_v2 import ExcelImportError
from app.services.excel_import_limits_v2 import MAX_EXCEL_IMPORT_BYTES


VALID_EXCEL_IMPORT_COLUMN_TYPES = {"text", "number", "date", "boolean"}
VALID_EXCEL_IMPORT_MERGE_CELL_STRATEGIES = {"preserveEmpty", "fill", "reject"}
DEFAULT_EXCEL_IMPORT_MERGE_CELL_STRATEGY = "preserveEmpty"


def validate_excel_import_file(content: bytes, filename: str) -> None:
    if len(content) > MAX_EXCEL_IMPORT_BYTES:
        raise ExcelImportError(
            "file_too_large",
            "Excel 文件超过 10MB，MVP 暂不支持导入",
            detail={"maxBytes": MAX_EXCEL_IMPORT_BYTES, "actualBytes": len(content)},
        )

    suffix = Path(filename).suffix.lower()
    if suffix == ".xlsm":
        raise ExcelImportError(
            "unsupported_file_type",
            "MVP 暂不支持 .xlsm 宏工作簿，请另存为 .xlsx 后再导入",
            detail={"suffix": suffix},
        )
    if suffix == ".xls":
        raise ExcelImportError(
            "unsupported_file_type",
            "MVP 暂不支持老版 .xls 文件，请另存为 .xlsx 后再导入",
            detail={"suffix": suffix},
        )
    if suffix != ".xlsx":
        raise ExcelImportError(
            "unsupported_file_type",
            "MVP 只支持 .xlsx 文件",
            detail={"suffix": suffix or None},
        )
    if not zipfile.is_zipfile(BytesIO(content)):
        raise ExcelImportError(
            "invalid_excel_file",
            "Excel 文件解析失败，请确认文件未损坏或加密",
            detail={"filename": filename},
        )


def parse_column_type_overrides(raw_column_types: str | None) -> list[str] | None:
    if raw_column_types is None or not raw_column_types.strip():
        return None
    try:
        parsed = json.loads(raw_column_types)
    except json.JSONDecodeError as exc:
        raise ExcelImportError(
            "invalid_column_types",
            "列类型覆盖参数不是合法 JSON",
            detail={"error": str(exc)},
        ) from exc
    if not isinstance(parsed, list):
        raise ExcelImportError("invalid_column_types", "列类型覆盖参数必须是数组")
    column_types: list[str] = []
    invalid_types: list[str] = []
    for value in parsed:
        column_type = str(value or "").strip().lower()
        if column_type not in VALID_EXCEL_IMPORT_COLUMN_TYPES:
            invalid_types.append(str(value))
        else:
            column_types.append(column_type)
    if invalid_types:
        raise ExcelImportError(
            "invalid_column_types",
            "列类型覆盖包含不支持的类型",
            detail={"invalidTypes": invalid_types, "allowedTypes": sorted(VALID_EXCEL_IMPORT_COLUMN_TYPES)},
        )
    return column_types


def parse_sheet_import_options(raw_sheet_options: str | None) -> dict[str, dict[str, Any]]:
    if raw_sheet_options is None or not str(raw_sheet_options).strip():
        return {}
    try:
        parsed = json.loads(raw_sheet_options)
    except json.JSONDecodeError as exc:
        raise ExcelImportError(
            "invalid_sheet_options",
            "sheetOptions 参数不是合法 JSON",
            detail={"error": str(exc)},
        ) from exc
    if not isinstance(parsed, dict):
        raise ExcelImportError("invalid_sheet_options", "sheetOptions 参数必须是对象")
    result: dict[str, dict[str, Any]] = {}
    invalid_sheets: list[str] = []
    for sheet_name, options in parsed.items():
        normalized_sheet_name = str(sheet_name).strip()
        if not normalized_sheet_name:
            continue
        if not isinstance(options, dict):
            invalid_sheets.append(normalized_sheet_name)
            continue
        result[normalized_sheet_name] = options
    if invalid_sheets:
        raise ExcelImportError(
            "invalid_sheet_options",
            "sheetOptions 中每个 sheet 的配置必须是对象",
            detail={"invalidSheets": invalid_sheets},
        )
    return result


def sheet_int_option(options: dict[str, Any], key: str, default: int | None) -> int | None:
    if key not in options or options.get(key) in (None, ""):
        return default
    try:
        return int(options[key])
    except (TypeError, ValueError) as exc:
        raise ExcelImportError(
            "invalid_sheet_options",
            f"sheetOptions.{key} 必须是整数",
            detail={"field": key, "value": options.get(key)},
        ) from exc


def parse_merge_cell_strategy(raw_strategy: str | None) -> str:
    if raw_strategy is None or not raw_strategy.strip():
        return DEFAULT_EXCEL_IMPORT_MERGE_CELL_STRATEGY
    aliases = {
        "preserveempty": "preserveEmpty",
        "preserve_empty": "preserveEmpty",
        "empty": "preserveEmpty",
        "fill": "fill",
        "reject": "reject",
        "cancel": "reject",
    }
    strategy = aliases.get(str(raw_strategy).strip().lower())
    if strategy is None:
        raise ExcelImportError(
            "invalid_merge_cell_strategy",
            "合并单元格导入策略不支持",
            detail={
                "strategy": raw_strategy,
                "allowedStrategies": sorted(VALID_EXCEL_IMPORT_MERGE_CELL_STRATEGIES),
            },
        )
    return strategy


def normalize_skip_rows(skip_rows: int | None) -> int:
    if skip_rows is None:
        return 0
    try:
        value = int(skip_rows)
    except (TypeError, ValueError) as exc:
        raise ExcelImportError(
            "invalid_skip_rows",
            "跳过行数必须是大于等于 0 的整数",
            detail={"skipRows": skip_rows},
        ) from exc
    if value < 0:
        raise ExcelImportError(
            "invalid_skip_rows",
            "跳过行数必须是大于等于 0 的整数",
            detail={"skipRows": skip_rows},
        )
    return value


def normalize_sheet_names(sheet_names: list[str] | None) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for value in sheet_names or []:
        name = str(value).strip()
        if not name or name in seen:
            continue
        seen.add(name)
        normalized.append(name)
    return normalized
