from __future__ import annotations

import re
from typing import Any

from app.services.excel_formula_numbers_v2 import normalize_formula_number, to_formula_number
from app.services.excel_formula_references_v2 import (
    formula_reference_text,
    indirect_formula_reference,
    offset_formula_reference,
    values_for_formula_reference,
)
from app.services.excel_named_ranges_v2 import FormulaNamedRanges


def formula_scalar_arg(
    arg: str,
    *,
    text_concat_evaluator: Any,
    formula_evaluator: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> Any:
    text = arg.strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        return text[1:-1].replace('""', '"')
    upper_text = text.upper()
    if upper_text == "TRUE":
        return True
    if upper_text == "FALSE":
        return False

    text_concat_value = text_concat_evaluator(
        text,
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if text_concat_value is not None:
        return text_concat_value

    referenced_values = values_for_formula_reference(
        text,
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if referenced_values is not None and len(referenced_values) == 1:
        return referenced_values[0]

    number = to_formula_number(text)
    if number is not None:
        return normalize_formula_number(number)
    if re.match(r"^[A-Za-z_][A-Za-z0-9_.]*\(.*\)$", text):
        return formula_evaluator(
            f"={text}",
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
    return None




def formula_values_arg(
    arg: str,
    *,
    scalar_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> list[Any] | None:
    offset_match = re.match(r"^OFFSET\((.*)\)$", arg.strip(), re.IGNORECASE)
    if offset_match:
        offset_reference = offset_formula_reference(
            offset_match.group(1),
            scalar_resolver=scalar_resolver,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if offset_reference is None:
            return None
        sheet_name, coordinate = offset_reference
        return values_for_formula_reference(
            formula_reference_text(sheet_name, coordinate),
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    indirect_match = re.match(r"^INDIRECT\((.*)\)$", arg.strip(), re.IGNORECASE)
    if indirect_match:
        indirect_reference = indirect_formula_reference(
            indirect_match.group(1),
            scalar_resolver=scalar_resolver,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if indirect_reference is None:
            return None
        sheet_name, coordinate = indirect_reference
        return values_for_formula_reference(
            formula_reference_text(sheet_name, coordinate),
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    referenced_values = values_for_formula_reference(
        arg,
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if referenced_values is not None:
        return referenced_values

    scalar = scalar_resolver(
        arg,
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if scalar is None:
        return None
    return [scalar]
