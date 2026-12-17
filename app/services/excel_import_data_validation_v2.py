from __future__ import annotations

import re
from typing import Any

from openpyxl.utils.cell import get_column_letter, range_boundaries

from app.services.excel_formula_syntax_v2 import split_formula_args
from app.services.excel_named_ranges_v2 import (
    FormulaNamedRanges,
    data_validation_named_range_unsupported_source,
    named_formula_reference,
)


def static_indirect_reference(formula_text: str) -> str | None:
    text = str(formula_text or "").strip()
    if text.startswith("="):
        text = text[1:].strip()
    match = re.match(r"^INDIRECT\((.*)\)$", text, re.IGNORECASE)
    if not match:
        return None
    args = split_formula_args(match.group(1))
    if len(args) < 1 or len(args) > 2:
        return None
    if len(args) == 2 and args[1].strip().upper() not in {"TRUE", "1"}:
        return None
    reference_arg = args[0].strip()
    if len(reference_arg) < 2 or reference_arg[0] != '"' or reference_arg[-1] != '"':
        return None
    reference_text = reference_arg[1:-1].replace('""', '"').strip()
    return reference_text or None


def indirect_unsupported_source(formula: Any) -> dict[str, Any] | None:
    formula_text = str(formula or "").strip()
    text = formula_text[1:].strip() if formula_text.startswith("=") else formula_text
    match = re.match(r"^INDIRECT\((.*)\)$", text, re.IGNORECASE)
    if not match:
        return None
    args = split_formula_args(match.group(1))
    if len(args) < 1 or len(args) > 2:
        return {"type": "dynamicIndirect", "formula": formula_text[:500], "reason": "invalid_argument_count"}
    if len(args) == 2 and args[1].strip().upper() not in {"TRUE", "1"}:
        return {"type": "dynamicIndirect", "formula": formula_text[:500], "reason": "r1c1_not_supported"}
    reference_arg = args[0].strip()
    if len(reference_arg) >= 2 and reference_arg[0] == '"' and reference_arg[-1] == '"':
        return {
            "type": "unresolvedIndirect",
            "formula": formula_text[:500],
            "reference": reference_arg[1:-1].replace('""', '"').strip()[:500],
        }
    return {"type": "dynamicIndirect", "formula": formula_text[:500], "reason": "dynamic_reference"}


def external_workbook_source(formula: Any) -> dict[str, Any] | None:
    formula_text = str(formula or "").strip()
    if formula_text.startswith("="):
        formula_text = formula_text[1:].strip()
    if "!" not in formula_text:
        return None
    sheet_part, range_ref = formula_text.rsplit("!", 1)
    source_name = sheet_part.strip()
    if len(source_name) >= 2 and source_name[0] == "'" and source_name[-1] == "'":
        source_name = source_name[1:-1].replace("''", "'")
    match = re.search(r"\[([^\]]+)\](.+)$", source_name)
    if not match:
        return None
    info: dict[str, Any] = {
        "type": "externalWorkbook",
        "workbook": match.group(1).strip(),
        "sheetName": match.group(2).strip(),
        "ref": range_ref.strip().replace("$", ""),
    }
    try:
        min_col, min_row, max_col, max_row = range_boundaries(info["ref"])
    except ValueError:
        return info
    info.update({"startRow": min_row, "endRow": max_row, "startCol": min_col, "endCol": max_col})
    return info


def data_validation_summary(validations: list[dict[str, Any]]) -> dict[str, Any]:
    by_type: dict[str, int] = {}
    by_unsupported_source: dict[str, int] = {}
    by_external_workbook: dict[str, int] = {}
    list_with_options_count = 0
    list_without_options_count = 0
    for validation in validations:
        validation_type = str(validation.get("type") or "custom")
        by_type[validation_type] = by_type.get(validation_type, 0) + 1
        if validation_type == "list":
            if validation.get("options"):
                list_with_options_count += 1
            else:
                list_without_options_count += 1
        unsupported_source = validation.get("unsupportedSource")
        if isinstance(unsupported_source, dict):
            source_type = str(unsupported_source.get("type") or "unknown")
            by_unsupported_source[source_type] = by_unsupported_source.get(source_type, 0) + 1
            if source_type == "externalWorkbook":
                workbook_name = str(unsupported_source.get("workbook") or "").strip()
                if workbook_name:
                    by_external_workbook[workbook_name] = by_external_workbook.get(workbook_name, 0) + 1
    return {
        "total": len(validations),
        "byType": dict(sorted(by_type.items())),
        "listWithOptionsCount": list_with_options_count,
        "listWithoutOptionsCount": list_without_options_count,
        "unsupportedSourceCount": sum(by_unsupported_source.values()),
        "byUnsupportedSource": dict(sorted(by_unsupported_source.items())),
        "externalWorkbookCount": sum(by_external_workbook.values()),
        "byExternalWorkbook": dict(sorted(by_external_workbook.items())),
    }


def unquote_excel_sheet_name(sheet_name: str) -> str:
    value = str(sheet_name or "").strip()
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    return value


def list_options_from_range(
    sheet: Any,
    formula: Any,
    named_ranges: FormulaNamedRanges | None = None,
) -> tuple[list[str], dict[str, Any] | None]:
    formula_text = str(formula or "").strip()
    if formula_text.startswith("="):
        formula_text = formula_text[1:].strip()
    if not formula_text or (len(formula_text) >= 2 and formula_text[0] == formula_text[-1] == '"'):
        return [], None
    indirect_reference = static_indirect_reference(formula_text)
    if indirect_reference is not None:
        formula_text = indirect_reference

    source_sheet_name = str(getattr(sheet, "title", "") or "")
    range_ref = formula_text
    if "!" in formula_text:
        sheet_part, range_ref = formula_text.rsplit("!", 1)
        source_sheet_name = unquote_excel_sheet_name(sheet_part)
    range_ref = range_ref.strip().replace("$", "")
    try:
        min_col, min_row, max_col, max_row = range_boundaries(range_ref)
    except ValueError:
        named_reference = named_formula_reference(formula_text, named_ranges, source_sheet_name)
        if named_reference is None:
            return [], None
        named_sheet_name, named_range_ref = named_reference
        source_sheet_name = named_sheet_name or source_sheet_name
        range_ref = named_range_ref.strip().replace("$", "")
        try:
            min_col, min_row, max_col, max_row = range_boundaries(range_ref)
        except ValueError:
            return [], None

    workbook = getattr(sheet, "parent", None)
    source_sheet = None
    if workbook is not None and source_sheet_name in getattr(workbook, "sheetnames", []):
        source_sheet = workbook[source_sheet_name]
    elif source_sheet_name == getattr(sheet, "title", None):
        source_sheet = sheet
    if source_sheet is None:
        return [], None

    options: list[str] = []
    for row in source_sheet.iter_rows(min_row=min_row, max_row=max_row, min_col=min_col, max_col=max_col):
        for cell in row:
            value = getattr(cell, "value", None)
            option = str(value).strip() if value is not None else ""
            if option:
                options.append(option)
                if len(options) >= 100:
                    break
        if len(options) >= 100:
            break
    normalized_ref = (
        f"{get_column_letter(min_col)}{min_row}"
        if min_col == max_col and min_row == max_row
        else f"{get_column_letter(min_col)}{min_row}:{get_column_letter(max_col)}{max_row}"
    )
    return options, {
        "sheetName": source_sheet_name,
        "ref": normalized_ref,
        "startRow": min_row,
        "endRow": max_row,
        "startCol": min_col,
        "endCol": max_col,
    }


def data_validation_infos(
    sheet: Any,
    named_ranges: FormulaNamedRanges | None = None,
) -> list[dict[str, Any]]:
    validations = list(getattr(getattr(sheet, "data_validations", None), "dataValidation", []) or [])
    result: list[dict[str, Any]] = []
    for validation in validations:
        ranges = str(getattr(validation, "sqref", ""))
        info: dict[str, Any] = {
            "type": getattr(validation, "type", None) or "custom",
            "ranges": ranges,
            "allowBlank": bool(getattr(validation, "allow_blank", False)),
        }
        regions: list[dict[str, Any]] = []
        for ref in ranges.split():
            try:
                min_col, min_row, max_col, max_row = range_boundaries(ref)
            except ValueError:
                continue
            regions.append({
                "ref": ref,
                "startRow": min_row,
                "endRow": max_row,
                "startCol": min_col,
                "endCol": max_col,
            })
        if regions:
            info["regions"] = regions
        formula1 = getattr(validation, "formula1", None)
        formula2 = getattr(validation, "formula2", None)
        if formula1 is not None:
            info["formula1"] = str(formula1)[:500]
            if info["type"] == "list":
                literal = str(formula1).strip()
                if len(literal) >= 2 and literal[0] == literal[-1] == '"':
                    info["options"] = [option.strip() for option in literal[1:-1].split(",")]
                else:
                    options, source_range = list_options_from_range(sheet, formula1, named_ranges)
                    if options:
                        info["options"] = options
                    if source_range:
                        info["sourceRange"] = source_range
                    unsupported_source = external_workbook_source(formula1)
                    if unsupported_source:
                        info["unsupportedSource"] = unsupported_source
                    elif not options and not source_range:
                        unsupported_source = data_validation_named_range_unsupported_source(
                            formula1,
                            named_ranges,
                            str(getattr(sheet, "title", "") or ""),
                        ) or indirect_unsupported_source(formula1)
                        if unsupported_source:
                            info["unsupportedSource"] = unsupported_source
        if formula2 is not None:
            info["formula2"] = str(formula2)[:500]
        operator_value = getattr(validation, "operator", None)
        if operator_value:
            info["operator"] = str(operator_value)
        if getattr(validation, "showDropDown", None) is not None:
            info["showDropDown"] = bool(getattr(validation, "showDropDown"))
        for source_attr, target_key, limit in (
            ("promptTitle", "promptTitle", 200),
            ("prompt", "prompt", 500),
            ("errorTitle", "errorTitle", 200),
            ("error", "error", 500),
        ):
            value = getattr(validation, source_attr, None)
            if value:
                info[target_key] = str(value)[:limit]
        result.append(info)
    return result
