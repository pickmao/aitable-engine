from __future__ import annotations

import ast
import json
import re
from datetime import date, datetime
from typing import Any

from openpyxl.utils.cell import column_index_from_string

from app.services.excel_formula_arithmetic_v2 import (
    evaluate_safe_arithmetic_node as _default_safe_arithmetic_evaluator,
)
from app.services.excel_formula_numbers_v2 import normalize_formula_number, to_formula_number
from app.services.excel_formula_references_v2 import (
    cell_value_for_formula,
    external_cell_value_for_formula,
    values_for_formula_reference,
)
from app.services.excel_formula_syntax_v2 import CELL_REF_PATTERN, SHEET_CELL_REF_PATTERN
from app.services.excel_import_diagnostics_v2 import formula_text_outside_strings
from app.services.excel_named_ranges_v2 import (
    FormulaNamedRanges,
    normalize_formula_sheet_name,
    sheet_names_match,
)


def transform_formula_outside_strings(expression: str, transform: Any) -> str:
    parts: list[str] = []
    outside_start = 0
    index = 0
    while index < len(expression):
        if expression[index] != '"':
            index += 1
            continue
        if outside_start < index:
            parts.append(transform(expression[outside_start:index]))
        string_start = index
        index += 1
        while index < len(expression):
            if expression[index] == '"' and index + 1 < len(expression) and expression[index + 1] == '"':
                index += 2
                continue
            if expression[index] == '"':
                index += 1
                break
            index += 1
        parts.append(expression[string_start:index])
        outside_start = index
    if outside_start < len(expression):
        parts.append(transform(expression[outside_start:]))
    return "".join(parts)


def normalize_excel_formula_expression(expression: str) -> str:
    def normalize_outside_strings(text: str) -> str:
        normalized = text.upper().replace("^", "**")
        normalized = normalized.replace("<>", "!=")
        return re.sub(r"(?<![<>=!])=(?!=)", "==", normalized)

    return transform_formula_outside_strings(expression, normalize_outside_strings)


def python_literal_for_formula_value(value: Any) -> str:
    if isinstance(value, bool):
        return "True" if value else "False"
    number = to_formula_number(value)
    if number is not None:
        return str(number)
    if value is None:
        return '""'
    if isinstance(value, (date, datetime)):
        value = value.isoformat()
    return json.dumps(str(value))


def evaluate_arithmetic_formula(
    expression: str,
    *,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
    safe_arithmetic_evaluator: Any = _default_safe_arithmetic_evaluator,
) -> Any:
    expression_outside_strings = formula_text_outside_strings(expression)
    if "[" in expression_outside_strings and "]" in expression_outside_strings:
        return None
    if re.search(r"[A-Z]{1,3}\$?\d+\s*:", expression, re.IGNORECASE):
        return None

    def replace_sheet_cell_reference(match: re.Match[str]) -> str:
        quoted_sheet_name, plain_sheet_name, col_name, row_text = match.groups()
        sheet_name = normalize_formula_sheet_name(quoted_sheet_name or plain_sheet_name)
        if sheet_names_match(sheet_name, current_sheet_name):
            value = cell_value_for_formula(
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                row_number=int(row_text),
                col_number=column_index_from_string(col_name),
                current_row_number=current_row_number,
            )
        else:
            value = external_cell_value_for_formula(
                sheet_name=sheet_name,
                workbook_data_rows=workbook_data_rows,
                row_number=int(row_text),
                col_number=column_index_from_string(col_name),
            )
        return python_literal_for_formula_value(value)

    def replace_cell_reference(match: re.Match[str]) -> str:
        col_name, row_text = match.groups()
        value = cell_value_for_formula(
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            row_number=int(row_text),
            col_number=column_index_from_string(col_name),
            current_row_number=current_row_number,
        )
        return python_literal_for_formula_value(value)

    def replace_named_reference(match: re.Match[str]) -> str:
        name = match.group(1)
        if match.string[match.end():].lstrip().startswith("("):
            return name
        referenced_values = values_for_formula_reference(
            name,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if referenced_values is None:
            return name
        if len(referenced_values) != 1:
            raise ValueError("named reference is not scalar")
        return python_literal_for_formula_value(referenced_values[0])

    try:
        python_expression = SHEET_CELL_REF_PATTERN.sub(replace_sheet_cell_reference, expression)
        python_expression = re.sub(CELL_REF_PATTERN.pattern, replace_cell_reference, python_expression, flags=re.IGNORECASE)
        python_expression = re.sub(
            r"(?<![A-Za-z0-9_.])([A-Za-z_][A-Za-z0-9_.]*)(?![A-Za-z0-9_.])",
            replace_named_reference,
            python_expression,
        )
        python_expression = normalize_excel_formula_expression(python_expression)
        parsed = ast.parse(python_expression, mode="eval")
        result = safe_arithmetic_evaluator(parsed)
        if isinstance(result, (bool, str)):
            return result
        if isinstance(result, (int, float)):
            return normalize_formula_number(float(result))
        return None
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError):
        return None
