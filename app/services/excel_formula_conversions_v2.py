from __future__ import annotations

from typing import Any

from openpyxl.utils.datetime import to_excel

from app.services.excel_formula_dates_v2 import to_formula_date
from app.services.excel_formula_datetime_values_v2 import parse_excel_timevalue_number
from app.services.excel_formula_numbers_v2 import (
    normalize_formula_number,
    parse_excel_numbervalue_number,
    parse_excel_value_date_number,
    parse_excel_value_number,
    to_formula_number,
)
from app.services.excel_formula_syntax_v2 import split_formula_args
from app.services.excel_formula_values_v2 import formula_text_value
from app.services.excel_named_ranges_v2 import FormulaNamedRanges


def evaluate_value_formula(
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
) -> int | float | None:
    args = split_formula_args(args_text)
    if len(args) != 1:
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
    number = parse_excel_value_number(value)
    if number is None:
        number = parse_excel_value_date_number(value)
    return None if number is None else normalize_formula_number(number)


def evaluate_numbervalue_formula(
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
) -> int | float | None:
    args = split_formula_args(args_text)
    if len(args) not in (1, 2, 3):
        return None

    def scalar_arg(index: int) -> Any:
        return scalar_resolver(
            args[index],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    decimal_separator = "."
    group_separator = ","
    if len(args) >= 2:
        decimal_separator = formula_text_value(scalar_arg(1))
    if len(args) == 3:
        group_separator = formula_text_value(scalar_arg(2))

    number = parse_excel_numbervalue_number(
        scalar_arg(0),
        decimal_separator=decimal_separator,
        group_separator=group_separator,
    )
    return None if number is None else normalize_formula_number(number)

def evaluate_datevalue_formula(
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
) -> int | None:
    args = split_formula_args(args_text)
    if len(args) != 1:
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
    parsed_date = to_formula_date(value)
    if parsed_date is None:
        return None
    return int(to_excel(parsed_date))




def evaluate_timevalue_formula(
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
) -> int | float | None:
    args = split_formula_args(args_text)
    if len(args) != 1:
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
    number = parse_excel_timevalue_number(value)
    return None if number is None else normalize_formula_number(number)

def evaluate_type_check_formula(
    function_name: str,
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
) -> bool | None:
    args = split_formula_args(args_text)
    if len(args) != 1:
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
    if function_name.upper() == "ISNUMBER":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if function_name.upper() == "ISERROR":
        return value is None
    if function_name.upper() == "ISTEXT":
        return isinstance(value, str)
    if function_name.upper() == "ISBLANK":
        return value is None or value == ""
    if function_name.upper() == "ISLOGICAL":
        return isinstance(value, bool)
    if function_name.upper() == "ISNONTEXT":
        return not isinstance(value, str)
    if function_name.upper() in {"ISEVEN", "ISODD"}:
        number = to_formula_number(value)
        if number is None:
            return None
        truncated = int(number)
        is_even = truncated % 2 == 0
        return is_even if function_name.upper() == "ISEVEN" else not is_even
    return None
