from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from io import BytesIO
from typing import Any

from openpyxl.utils.cell import get_column_letter, range_boundaries

from app.services.excel_formula_syntax_v2 import split_formula_args


FormulaRangeRef = tuple[str | None, str]
FormulaNamedRangeEntry = FormulaRangeRef | dict[str, Any]
FormulaNamedRanges = dict[str, dict[str, FormulaNamedRangeEntry]]
GLOBAL_NAMED_RANGE_SCOPE = ""

FORMULA_REFERENCE_PATTERN = re.compile(
    r"^(?:(?:'((?:[^']|'')+)'|([A-Za-z_][A-Za-z0-9_ .-]*))!)?(\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?)$",
    re.IGNORECASE,
)


def normalize_formula_sheet_name(sheet_name: str) -> str:
    return sheet_name.replace("''", "'")


def sheet_names_match(left: str | None, right: str | None) -> bool:
    return bool(left and right and left.lower() == right.lower())


def workbook_rows_for_sheet(
    sheet_name: str,
    workbook_data_rows: dict[str, list[list[Any]]] | None,
) -> list[list[Any]] | None:
    if not workbook_data_rows:
        return None
    if sheet_name in workbook_data_rows:
        return workbook_data_rows[sheet_name]
    sheet_name_lower = sheet_name.lower()
    for title, rows in workbook_data_rows.items():
        if title.lower() == sheet_name_lower:
            return rows
    return None


def parse_formula_reference(reference: str) -> FormulaRangeRef | None:
    match = FORMULA_REFERENCE_PATTERN.match(reference.strip())
    if not match:
        return None
    quoted_sheet_name, plain_sheet_name, coordinate = match.groups()
    sheet_name = quoted_sheet_name or plain_sheet_name
    if sheet_name is not None:
        sheet_name = normalize_formula_sheet_name(sheet_name)
    return sheet_name, coordinate.replace("$", "").upper()


def _parse_static_integer(value: str) -> int | None:
    text = str(value or "").strip()
    if text.startswith("="):
        text = text[1:].strip()
    if not re.fullmatch(r"[+-]?\d+", text):
        return None
    try:
        return int(text)
    except ValueError:
        return None


def parse_static_offset_reference(attr_text: str) -> FormulaRangeRef | None:
    text = str(attr_text or "").strip()
    if text.startswith("="):
        text = text[1:].strip()
    match = re.match(r"^OFFSET\((.*)\)$", text, re.IGNORECASE)
    if not match:
        return None
    args = split_formula_args(match.group(1))
    if len(args) < 3 or len(args) > 5:
        return None
    base_reference = parse_formula_reference(args[0])
    if base_reference is None:
        return None
    sheet_name, coordinate = base_reference
    row_offset = _parse_static_integer(args[1])
    col_offset = _parse_static_integer(args[2])
    if row_offset is None or col_offset is None:
        return None
    try:
        base_min_col, base_min_row, base_max_col, base_max_row = range_boundaries(coordinate)
    except ValueError:
        return None
    base_height = base_max_row - base_min_row + 1
    base_width = base_max_col - base_min_col + 1
    height = _parse_static_integer(args[3]) if len(args) >= 4 else base_height
    width = _parse_static_integer(args[4]) if len(args) >= 5 else base_width
    if height is None or width is None or height <= 0 or width <= 0:
        return None
    start_row = base_min_row + row_offset
    start_col = base_min_col + col_offset
    if start_row < 1 or start_col < 1:
        return None
    end_row = start_row + height - 1
    end_col = start_col + width - 1
    coordinate_ref = (
        f"{get_column_letter(start_col)}{start_row}"
        if start_row == end_row and start_col == end_col
        else f"{get_column_letter(start_col)}{start_row}:{get_column_letter(end_col)}{end_row}"
    )
    return sheet_name, coordinate_ref


def _store_named_range(
    named_ranges: FormulaNamedRanges,
    *,
    name: str,
    attr_text: str | None,
    local_sheet_id: Any,
    sheet_names: list[str],
) -> None:
    normalized_name = str(name).strip()
    if not normalized_name or normalized_name.lower().startswith("_xlnm.") or not attr_text:
        return
    if local_sheet_id is None:
        scope = GLOBAL_NAMED_RANGE_SCOPE
    else:
        try:
            scope = str(sheet_names[int(local_sheet_id)]).lower()
        except (IndexError, TypeError, ValueError):
            return
    parsed_reference = parse_formula_reference(str(attr_text)) or parse_static_offset_reference(str(attr_text))
    entry: FormulaNamedRangeEntry = (
        parsed_reference
        if parsed_reference is not None
        else {"kind": "unsupported", "formula": str(attr_text).strip()[:500]}
    )
    named_ranges.setdefault(normalized_name.lower(), {})[scope] = entry


def workbook_named_ranges_from_xml(content: bytes, sheet_names: list[str]) -> FormulaNamedRanges:
    named_ranges: FormulaNamedRanges = {}
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            workbook_xml = archive.read("xl/workbook.xml")
    except (KeyError, OSError, zipfile.BadZipFile):
        return named_ranges
    try:
        root = ET.fromstring(workbook_xml)
    except ET.ParseError:
        return named_ranges
    namespace_match = re.match(r"^\{(.+)\}", root.tag)
    namespace = namespace_match.group(1) if namespace_match else ""
    defined_name_tag = f"{{{namespace}}}definedName" if namespace else "definedName"
    for element in root.findall(f".//{defined_name_tag}"):
        _store_named_range(
            named_ranges,
            name=element.attrib.get("name", ""),
            attr_text=element.text,
            local_sheet_id=element.attrib.get("localSheetId"),
            sheet_names=sheet_names,
        )
    return named_ranges


def workbook_named_ranges(workbook: Any, content: bytes | None = None) -> FormulaNamedRanges:
    sheet_names = list(getattr(workbook, "sheetnames", []))
    named_ranges: FormulaNamedRanges = {}
    if content is not None:
        named_ranges.update(workbook_named_ranges_from_xml(content, sheet_names))
    for name, definition in getattr(workbook, "defined_names", {}).items():
        normalized_name = str(name).strip()
        if not normalized_name or normalized_name.lower().startswith("_xlnm."):
            continue
        try:
            destinations = list(definition.destinations)
        except (AttributeError, TypeError, ValueError):
            destinations = []
        if destinations:
            sheet_name, coordinate = destinations[0]
            escaped_sheet_name = str(sheet_name).replace("'", "''")
            attr_text = f"'{escaped_sheet_name}'!{coordinate}"
        else:
            attr_text = getattr(definition, "attr_text", None)
        _store_named_range(
            named_ranges,
            name=normalized_name,
            attr_text=attr_text,
            local_sheet_id=getattr(definition, "localSheetId", None),
            sheet_names=sheet_names,
        )
    return named_ranges


def named_formula_entry(
    reference: str,
    named_ranges: FormulaNamedRanges | None,
    current_sheet_name: str | None = None,
) -> FormulaNamedRangeEntry | None:
    if not named_ranges:
        return None
    lookup_name = str(reference or "").strip()
    if lookup_name.startswith("="):
        lookup_name = lookup_name[1:].strip()
    scoped_references = named_ranges.get(lookup_name.lower())
    if not scoped_references:
        return None
    if current_sheet_name:
        sheet_scoped_reference = scoped_references.get(current_sheet_name.lower())
        if sheet_scoped_reference is not None:
            return sheet_scoped_reference
    return scoped_references.get(GLOBAL_NAMED_RANGE_SCOPE)


def named_formula_reference(
    reference: str,
    named_ranges: FormulaNamedRanges | None,
    current_sheet_name: str | None = None,
) -> FormulaRangeRef | None:
    entry = named_formula_entry(reference, named_ranges, current_sheet_name)
    return entry if isinstance(entry, tuple) else None


def data_validation_named_range_unsupported_source(
    formula: Any,
    named_ranges: FormulaNamedRanges | None,
    current_sheet_name: str | None = None,
) -> dict[str, Any] | None:
    formula_text = str(formula or "").strip()
    if formula_text.startswith("="):
        formula_text = formula_text[1:].strip()
    entry = named_formula_entry(formula_text, named_ranges, current_sheet_name)
    if not isinstance(entry, dict) or entry.get("kind") != "unsupported":
        return None
    result = {
        "type": "dynamicNamedRange",
        "name": formula_text,
        "formula": str(entry.get("formula") or "")[:500],
    }
    if current_sheet_name:
        result["currentSheetName"] = current_sheet_name
    return result
