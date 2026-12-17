from __future__ import annotations

import re
from typing import Any

from openpyxl.cell.cell import Cell

from app.services.excel_import_limits_v2 import (
    MAX_EXCEL_IMPORT_BYTES,
    MAX_EXCEL_IMPORT_COLUMNS,
    MAX_EXCEL_IMPORT_ROWS,
)


EXCEL_DYNAMIC_ARRAY_FUNCTIONS = {
    "FILTER",
    "SORT",
    "SORTBY",
    "UNIQUE",
    "SEQUENCE",
    "RANDARRAY",
    "TOCOL",
    "TOROW",
    "TAKE",
    "DROP",
    "CHOOSECOLS",
    "CHOOSEROWS",
    "HSTACK",
    "VSTACK",
    "WRAPCOLS",
    "WRAPROWS",
}

def warning(warning_type: str, message: str, **detail: Any) -> dict[str, Any]:
    if warning_type == "hyperlinks_imported_as_metadata":
        message = "Detected hyperlinks; cell display values were preserved and link targets were imported as Excel metadata"
    if warning_type == "data_validations_imported_as_metadata":
        message = "Detected data validation rules; cell values were preserved and validation rules were imported as Excel metadata"
    if warning_type == "comments_imported_as_metadata":
        message = "Detected comments; cell values were preserved and comments were imported as Excel metadata"
    if warning_type == "images_imported_as_metadata":
        message = "Detected images; image anchors, dimensions, and small thumbnails were imported as Excel metadata"
    if warning_type == "charts_imported_as_metadata":
        message = "Detected charts; chart objects were not rendered, but chart anchors and descriptors were imported as Excel metadata"
    if warning_type == "pivot_tables_imported_as_metadata":
        message = "Detected pivot tables; pivot objects were not recalculated, but descriptors were imported as Excel metadata"
    result: dict[str, Any] = {"type": warning_type, "message": message}
    if detail:
        result["detail"] = detail
    return result


def warning_summary(warnings: list[dict[str, Any]]) -> dict[str, Any]:
    types: dict[str, int] = {}
    for warning in warnings:
        warning_type = str(warning.get("type") or "unknown")
        types[warning_type] = types.get(warning_type, 0) + 1
    return {
        "count": len(warnings),
        "types": dict(sorted(types.items())),
    }


def excel_import_diagnostics(
    *,
    filename: str,
    file_size_bytes: int | None = None,
    sheet_name: str | None = None,
    sheets: list[str] | None = None,
    rows: int | None = None,
    columns: int | None = None,
    warnings: list[dict[str, Any]] | None = None,
    imported_sheet_count: int | None = None,
    failed_sheets: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    diagnostics: dict[str, Any] = {
        "filename": filename,
        "limits": {
            "maxBytes": MAX_EXCEL_IMPORT_BYTES,
            "maxRows": MAX_EXCEL_IMPORT_ROWS,
            "maxColumns": MAX_EXCEL_IMPORT_COLUMNS,
        },
        "warningSummary": warning_summary(warnings or []),
    }
    if file_size_bytes is not None:
        diagnostics["fileSizeBytes"] = file_size_bytes
    if sheet_name:
        diagnostics["sheetName"] = sheet_name
    if sheets is not None:
        diagnostics["sheetCount"] = len(sheets)
        diagnostics["sheets"] = sheets[:50]
    if rows is not None:
        diagnostics["rows"] = rows
    if columns is not None:
        diagnostics["columns"] = columns
    if imported_sheet_count is not None:
        diagnostics["importedSheetCount"] = imported_sheet_count
    if failed_sheets is not None:
        diagnostics["failedSheetCount"] = len(failed_sheets)
        if failed_sheets:
            diagnostics["failedSheets"] = failed_sheets[:20]
    return diagnostics


def batch_sheet_failure_summary(
    failed_sheets: list[dict[str, Any]],
    *,
    selected_sheet_count: int,
    imported_sheet_count: int,
) -> dict[str, Any]:
    by_reason: dict[str, int] = {}
    by_reason_sheet_names: dict[str, list[str]] = {}
    failed_sheet_names: list[str] = []
    for failed_sheet in failed_sheets:
        reason = str(failed_sheet.get("reason") or "unknown")
        by_reason[reason] = by_reason.get(reason, 0) + 1
        sheet_name = str(failed_sheet.get("sheetName") or "")
        if sheet_name:
            failed_sheet_names.append(sheet_name)
            by_reason_sheet_names.setdefault(reason, []).append(sheet_name)
    return {
        "selectedSheetCount": selected_sheet_count,
        "importedSheetCount": imported_sheet_count,
        "failedSheetCount": len(failed_sheets),
        "failedSheetNames": failed_sheet_names[:20],
        "byReason": dict(sorted(by_reason.items())),
        "byReasonSheetNames": {
            reason: sheet_names[:20]
            for reason, sheet_names in sorted(by_reason_sheet_names.items())
        },
    }


def multiple_sheets_summary(sheet_names: list[str], selected_sheet_name: str) -> dict[str, Any]:
    other_sheets = [sheet_name for sheet_name in sheet_names if sheet_name != selected_sheet_name]
    selected_sheet_position = sheet_names.index(selected_sheet_name) + 1 if selected_sheet_name in sheet_names else None
    return {
        "visibleSheetCount": len(sheet_names),
        "selectedSheetName": selected_sheet_name,
        "selectedSheetPosition": selected_sheet_position,
        "otherSheetCount": len(other_sheets),
        "otherSheets": other_sheets[:20],
        "otherSheetsTruncatedCount": max(0, len(other_sheets) - 20),
    }


def formula_text_outside_strings(formula: Any) -> str:
    text = str(formula or "")
    result: list[str] = []
    in_string = False
    index = 0
    while index < len(text):
        char = text[index]
        if char == '"':
            if in_string and index + 1 < len(text) and text[index + 1] == '"':
                index += 2
                continue
            in_string = not in_string
            index += 1
            continue
        if not in_string:
            result.append(char)
        index += 1
    return "".join(result)


def formula_uses_dynamic_array_feature(formula: Any) -> bool:
    features = formula_dynamic_array_features(formula)
    return bool(features["hasSpillReference"] or features["dynamicFunctions"])


def formula_dynamic_array_features(formula: Any) -> dict[str, Any]:
    text = formula_text_outside_strings(formula).upper()
    dynamic_functions: list[str] = []
    for function_name in sorted(EXCEL_DYNAMIC_ARRAY_FUNCTIONS):
        if re.search(rf"(?<![A-Z0-9_]){re.escape(function_name)}\s*\(", text):
            dynamic_functions.append(function_name)
    return {
        "hasSpillReference": "#" in text,
        "dynamicFunctions": dynamic_functions,
    }


def merge_dynamic_array_feature_summary(
    summary: dict[str, Any],
    formula: Any,
) -> None:
    features = formula_dynamic_array_features(formula)
    if features["hasSpillReference"] or features["dynamicFunctions"]:
        summary["dynamicArrayCount"] += 1
    if features["hasSpillReference"]:
        summary["spillReferenceCount"] += 1
    if features["dynamicFunctions"]:
        summary["dynamicFunctionCount"] += 1
    for function_name in features["dynamicFunctions"]:
        by_dynamic_function = summary["byDynamicFunction"]
        by_dynamic_function[function_name] = by_dynamic_function.get(function_name, 0) + 1


def external_workbook_names_for_formula(formula: Any) -> list[str]:
    text = formula_text_outside_strings(formula)
    names: list[str] = []
    for match in re.finditer(r"\[([^\[\]]+)\]", text):
        workbook_name = match.group(1).strip()
        if not re.search(r"\.(?:xlsx|xlsm|xlsb|xls|csv)$", workbook_name, re.IGNORECASE):
            continue
        names.append(workbook_name[:200])
    return names


def formula_function_name(formula: Any) -> str:
    text = str(formula or "").strip()
    if text.startswith("="):
        text = text[1:].strip()
    match = re.match(r"^([A-Z][A-Z0-9_.]*)\s*\(", text, re.IGNORECASE)
    if not match:
        return "expression"
    return match.group(1).upper()


def formula_warning_summary(
    formula_cells: list[Cell],
    *,
    cached: int,
    calculated: int,
    fallback: int,
    fallback_cells: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    by_function: dict[str, int] = {}
    fallback_by_function: dict[str, int] = {}
    external_reference_count = 0
    by_external_workbook: dict[str, int] = {}
    dynamic_feature_summary: dict[str, Any] = {
        "dynamicArrayCount": 0,
        "spillReferenceCount": 0,
        "dynamicFunctionCount": 0,
        "byDynamicFunction": {},
    }
    for cell in formula_cells:
        formula = getattr(cell, "value", None)
        function_name = formula_function_name(formula)
        by_function[function_name] = by_function.get(function_name, 0) + 1
        formula_text = formula_text_outside_strings(formula)
        merge_dynamic_array_feature_summary(dynamic_feature_summary, formula)
        if "[" in formula_text and "]" in formula_text:
            external_reference_count += 1
        for workbook_name in external_workbook_names_for_formula(formula):
            by_external_workbook[workbook_name] = by_external_workbook.get(workbook_name, 0) + 1
    for fallback_cell in fallback_cells or []:
        function_name = formula_function_name(fallback_cell.get("formula"))
        fallback_by_function[function_name] = fallback_by_function.get(function_name, 0) + 1
    return {
        "total": len(formula_cells),
        "cached": cached,
        "calculated": calculated,
        "fallback": fallback,
        "byFunction": dict(sorted(by_function.items())),
        "fallbackByFunction": dict(sorted(fallback_by_function.items())),
        "dynamicArrayCount": dynamic_feature_summary["dynamicArrayCount"],
        "spillReferenceCount": dynamic_feature_summary["spillReferenceCount"],
        "dynamicFunctionCount": dynamic_feature_summary["dynamicFunctionCount"],
        "byDynamicFunction": dict(sorted(dynamic_feature_summary["byDynamicFunction"].items())),
        "externalReferenceCount": external_reference_count,
        "externalWorkbookCount": sum(by_external_workbook.values()),
        "byExternalWorkbook": dict(sorted(by_external_workbook.items())),
    }


def formula_cell_warning_summary(formula_infos: list[dict[str, Any]]) -> dict[str, Any]:
    by_function: dict[str, int] = {}
    external_reference_count = 0
    by_external_workbook: dict[str, int] = {}
    dynamic_feature_summary: dict[str, Any] = {
        "dynamicArrayCount": 0,
        "spillReferenceCount": 0,
        "dynamicFunctionCount": 0,
        "byDynamicFunction": {},
    }
    for formula_info in formula_infos:
        formula = formula_info.get("formula")
        function_name = formula_function_name(formula)
        by_function[function_name] = by_function.get(function_name, 0) + 1
        formula_text = formula_text_outside_strings(formula)
        merge_dynamic_array_feature_summary(dynamic_feature_summary, formula)
        if "[" in formula_text and "]" in formula_text:
            external_reference_count += 1
        for workbook_name in external_workbook_names_for_formula(formula):
            by_external_workbook[workbook_name] = by_external_workbook.get(workbook_name, 0) + 1
    return {
        "total": len(formula_infos),
        "byFunction": dict(sorted(by_function.items())),
        "dynamicArrayCount": dynamic_feature_summary["dynamicArrayCount"],
        "spillReferenceCount": dynamic_feature_summary["spillReferenceCount"],
        "dynamicFunctionCount": dynamic_feature_summary["dynamicFunctionCount"],
        "byDynamicFunction": dict(sorted(dynamic_feature_summary["byDynamicFunction"].items())),
        "externalReferenceCount": external_reference_count,
        "externalWorkbookCount": sum(by_external_workbook.values()),
        "byExternalWorkbook": dict(sorted(by_external_workbook.items())),
    }
