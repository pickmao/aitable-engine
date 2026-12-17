from __future__ import annotations

from typing import Any

from app.services.excel_formula_lookup_v2 import lookup_equal as _formula_lookup_equal
from app.services.excel_formula_numbers_v2 import to_formula_number as _to_formula_number
from app.services.excel_formula_syntax_v2 import split_formula_args as _split_formula_args
from app.services.excel_formula_values_v2 import formula_text_value as _formula_text_value


def evaluate_error_fallback_formula(
    args_text: str,
    *,
    scalar_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> Any:
    args = _split_formula_args(args_text)
    if len(args) != 2:
        return None
    value = scalar_resolver(
        args[0],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if value is not None:
        return value
    return scalar_resolver(
        args[1],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )


def split_text_concat_parts(expression: str) -> list[str] | None:
    parts: list[str] = []
    start = 0
    depth = 0
    index = 0
    while index < len(expression):
        char = expression[index]
        if char == '"':
            index += 1
            while index < len(expression):
                if expression[index] == '"' and index + 1 < len(expression) and expression[index + 1] == '"':
                    index += 2
                    continue
                if expression[index] == '"':
                    index += 1
                    break
                index += 1
            continue
        if char == "(":
            depth += 1
        elif char == ")" and depth > 0:
            depth -= 1
        elif char == "&" and depth == 0:
            part = expression[start:index].strip()
            if not part:
                return None
            parts.append(part)
            start = index + 1
        index += 1

    if not parts:
        return None
    final_part = expression[start:].strip()
    if not final_part:
        return None
    parts.append(final_part)
    return parts


def evaluate_text_concat_expression(
    expression: str,
    *,
    argument_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> str | None:
    parts = split_text_concat_parts(expression)
    if parts is None:
        return None
    values: list[str] = []
    for part in parts:
        value = argument_resolver(
            part,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if value is None:
            return None
        values.append(_formula_text_value(value))
    return "".join(values)


def evaluate_formula_arg_value(
    arg: str,
    *,
    scalar_resolver: Any,
    formula_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> Any:
    value = scalar_resolver(
        arg,
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if value is not None:
        return value
    return formula_resolver(
        f"={arg}",
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )


def evaluate_multi_branch_formula(
    function_name: str,
    args_text: str,
    *,
    argument_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> Any:
    args = _split_formula_args(args_text)
    function_name = function_name.upper()
    if function_name == "IFS":
        if len(args) < 2 or len(args) % 2:
            return None
        for index in range(0, len(args), 2):
            condition = argument_resolver(
                args[index],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
            if condition is None:
                return None
            if bool(condition):
                return argument_resolver(
                    args[index + 1],
                    evaluated_rows=evaluated_rows,
                    current_row_values=current_row_values,
                    data_rows=data_rows,
                    current_row_number=current_row_number,
                    current_sheet_name=current_sheet_name,
                    workbook_data_rows=workbook_data_rows,
                    named_ranges=named_ranges,
                )
        return None

    if function_name == "SWITCH":
        if len(args) < 3:
            return None
        expression_value = argument_resolver(
            args[0],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if expression_value is None:
            return None
        has_default = len(args) % 2 == 0
        pair_limit = len(args) - 1 if has_default else len(args)
        for index in range(1, pair_limit, 2):
            case_value = argument_resolver(
                args[index],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
            if case_value is None:
                return None
            if _formula_lookup_equal(expression_value, case_value):
                return argument_resolver(
                    args[index + 1],
                    evaluated_rows=evaluated_rows,
                    current_row_values=current_row_values,
                    data_rows=data_rows,
                    current_row_number=current_row_number,
                    current_sheet_name=current_sheet_name,
                    workbook_data_rows=workbook_data_rows,
                    named_ranges=named_ranges,
                )
        if has_default:
            return argument_resolver(
                args[-1],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )

    if function_name == "CHOOSE":
        if len(args) < 2:
            return None
        index_value = argument_resolver(
            args[0],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        index_number = _to_formula_number(index_value)
        if index_number is None or not index_number.is_integer():
            return None
        choice_index = int(index_number)
        if choice_index < 1 or choice_index >= len(args):
            return None
        return argument_resolver(
            args[choice_index],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
    return None
