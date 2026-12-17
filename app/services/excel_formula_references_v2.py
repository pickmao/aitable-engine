from __future__ import annotations

import re
from typing import Any

from openpyxl.utils.cell import column_index_from_string, get_column_letter, range_boundaries

from app.services.excel_formula_syntax_v2 import CELL_REF_PATTERN
from app.services.excel_formula_syntax_v2 import split_formula_args
from app.services.excel_formula_numbers_v2 import to_formula_number
from app.services.excel_formula_values_v2 import formula_text_value
from app.services.excel_named_ranges_v2 import (
    FormulaNamedRanges,
    named_formula_reference as _named_formula_reference,
    parse_formula_reference as _parse_formula_reference,
    sheet_names_match as _sheet_names_match,
    workbook_rows_for_sheet as _workbook_rows_for_sheet,
)


def external_cell_value_for_formula(
    *,
    sheet_name: str,
    workbook_data_rows: dict[str, list[list[Any]]] | None,
    row_number: int,
    col_number: int,
) -> Any:
    rows = _workbook_rows_for_sheet(sheet_name, workbook_data_rows)
    if rows is None:
        return None
    row_index = row_number - 1
    col_index = col_number - 1
    if row_index < 0 or col_index < 0:
        return None
    if row_index < len(rows) and col_index < len(rows[row_index]):
        return rows[row_index][col_index]
    return None


def cell_value_for_formula(
    *,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    row_number: int,
    col_number: int,
    current_row_number: int,
) -> Any:
    row_index = row_number - 1
    col_index = col_number - 1
    if row_index < 0 or col_index < 0:
        return None
    if row_number == current_row_number and col_index < len(current_row_values):
        return current_row_values[col_index]
    if row_index < len(evaluated_rows) and col_index < len(evaluated_rows[row_index]):
        return evaluated_rows[row_index][col_index]
    if row_index < len(data_rows) and col_index < len(data_rows[row_index]):
        return data_rows[row_index][col_index]
    return None


def values_for_formula_reference(
    reference: str,
    *,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> list[Any] | None:
    parsed_reference = _parse_formula_reference(reference)
    if parsed_reference is None:
        parsed_reference = _named_formula_reference(reference, named_ranges, current_sheet_name)
        if parsed_reference is None:
            return None
    sheet_name, normalized_reference = parsed_reference
    use_current_sheet = sheet_name is None or _sheet_names_match(sheet_name, current_sheet_name)

    def cell_value(row_number: int, col_number: int) -> Any:
        if use_current_sheet:
            return cell_value_for_formula(
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                row_number=row_number,
                col_number=col_number,
                current_row_number=current_row_number,
            )
        assert sheet_name is not None
        return external_cell_value_for_formula(
            sheet_name=sheet_name,
            workbook_data_rows=workbook_data_rows,
            row_number=row_number,
            col_number=col_number,
        )

    if ":" in normalized_reference:
        min_col, min_row, max_col, max_row = range_boundaries(normalized_reference)
        values: list[Any] = []
        for row_number in range(min_row, max_row + 1):
            for col_number in range(min_col, max_col + 1):
                values.append(cell_value(row_number, col_number))
        return values

    match = CELL_REF_PATTERN.match(normalized_reference)
    if not match:
        return None
    col_name, row_text = match.groups()
    return [cell_value(int(row_text), column_index_from_string(col_name))]


def bounds_for_formula_reference(
    reference: str,
    *,
    current_sheet_name: str | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> tuple[int, int, int, int] | None:
    parsed_reference = _parse_formula_reference(reference)
    if parsed_reference is None:
        parsed_reference = _named_formula_reference(reference, named_ranges, current_sheet_name)
        if parsed_reference is None:
            return None
    _, normalized_reference = parsed_reference
    if ":" in normalized_reference:
        min_col, min_row, max_col, max_row = range_boundaries(normalized_reference)
        return min_col, min_row, max_col, max_row

    match = CELL_REF_PATTERN.match(normalized_reference)
    if not match:
        return None
    col_name, row_text = match.groups()
    col_number = column_index_from_string(col_name)
    row_number = int(row_text)
    return col_number, row_number, col_number, row_number


def format_excel_address_sheet_prefix(sheet_text: str | None) -> str:
    if sheet_text is None or sheet_text == "":
        return ""
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", sheet_text):
        return f"{sheet_text}!"
    escaped_sheet_text = sheet_text.replace("'", "''")
    return f"'{escaped_sheet_text}'!"


def format_excel_address(
    row_number: int,
    column_number: int,
    *,
    abs_num: int = 1,
    a1_style: bool = True,
    sheet_text: str | None = None,
) -> str | None:
    if row_number < 1 or row_number > 1_048_576 or column_number < 1 or column_number > 16_384:
        return None
    if abs_num not in {1, 2, 3, 4}:
        return None
    sheet_prefix = format_excel_address_sheet_prefix(sheet_text)
    if a1_style:
        column_text = get_column_letter(column_number)
        if abs_num in {1, 3}:
            column_text = f"${column_text}"
        row_text = str(row_number)
        if abs_num in {1, 2}:
            row_text = f"${row_text}"
        return f"{sheet_prefix}{column_text}{row_text}"

    row_text = f"R{row_number}" if abs_num in {1, 2} else f"R[{row_number}]"
    column_text = f"C{column_number}" if abs_num in {1, 3} else f"C[{column_number}]"
    return f"{sheet_prefix}{row_text}{column_text}"


def formula_reference_text(sheet_name: str | None, coordinate: str) -> str:
    return f"{format_excel_address_sheet_prefix(sheet_name)}{coordinate}" if sheet_name else coordinate


def matrix_for_formula_reference(
    reference: str,
    *,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> list[list[Any]] | None:
    parsed_reference = _parse_formula_reference(reference)
    if parsed_reference is None:
        parsed_reference = _named_formula_reference(reference, named_ranges, current_sheet_name)
        if parsed_reference is None:
            return None
    sheet_name, normalized_reference = parsed_reference
    if ":" not in normalized_reference:
        return None

    use_current_sheet = sheet_name is None or _sheet_names_match(sheet_name, current_sheet_name)

    def cell_value(row_number: int, col_number: int) -> Any:
        if use_current_sheet:
            return cell_value_for_formula(
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                row_number=row_number,
                col_number=col_number,
                current_row_number=current_row_number,
            )
        assert sheet_name is not None
        return external_cell_value_for_formula(
            sheet_name=sheet_name,
            workbook_data_rows=workbook_data_rows,
            row_number=row_number,
            col_number=col_number,
        )

    min_col, min_row, max_col, max_row = range_boundaries(normalized_reference)
    matrix: list[list[Any]] = []
    for row_number in range(min_row, max_row + 1):
        matrix.append([cell_value(row_number, col_number) for col_number in range(min_col, max_col + 1)])
    return matrix


def offset_formula_reference(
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
) -> FormulaRangeRef | None:
    args = split_formula_args(args_text)
    if len(args) < 3 or len(args) > 5:
        return None
    base_reference = _parse_formula_reference(args[0])
    if base_reference is None:
        base_reference = _named_formula_reference(args[0], named_ranges, current_sheet_name)
        if base_reference is None:
            return None
    sheet_name, coordinate = base_reference
    try:
        base_min_col, base_min_row, base_max_col, base_max_row = range_boundaries(coordinate)
    except ValueError:
        return None

    def integer_arg(index: int) -> int | None:
        value = scalar_resolver(
            args[index],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        number = to_formula_number(value)
        if number is None or not number.is_integer():
            return None
        return int(number)

    row_offset = integer_arg(1)
    col_offset = integer_arg(2)
    if row_offset is None or col_offset is None:
        return None
    base_height = base_max_row - base_min_row + 1
    base_width = base_max_col - base_min_col + 1
    height = integer_arg(3) if len(args) >= 4 else base_height
    width = integer_arg(4) if len(args) >= 5 else base_width
    if height is None or width is None or height <= 0 or width <= 0:
        return None

    start_row = base_min_row + row_offset
    start_col = base_min_col + col_offset
    end_row = start_row + height - 1
    end_col = start_col + width - 1
    if start_row < 1 or start_col < 1 or end_row > 1_048_576 or end_col > 16_384:
        return None
    coordinate_ref = (
        f"{get_column_letter(start_col)}{start_row}"
        if start_row == end_row and start_col == end_col
        else f"{get_column_letter(start_col)}{start_row}:{get_column_letter(end_col)}{end_row}"
    )
    return sheet_name, coordinate_ref


def indirect_formula_reference(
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
) -> FormulaRangeRef | None:
    args = split_formula_args(args_text)
    if len(args) < 1 or len(args) > 2:
        return None
    if len(args) == 2:
        a1_value = scalar_resolver(
            args[1],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if isinstance(a1_value, bool):
            if not a1_value:
                return None
        else:
            a1_number = to_formula_number(a1_value)
            if a1_number is None or not a1_number.is_integer() or int(a1_number) != 1:
                return None

    reference_value = scalar_resolver(
        args[0],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    reference_text = formula_text_value(reference_value).strip()
    if not reference_text:
        return None
    return _parse_formula_reference(reference_text) or _named_formula_reference(
        reference_text,
        named_ranges,
        current_sheet_name,
    )

def evaluate_reference_info_formula(
    function_name: str,
    args_text: str,
    *,
    scalar_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_column_number: int | None = None,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> int | str | None:
    normalized_function_name = function_name.upper()
    args = split_formula_args(args_text)
    if normalized_function_name == "ADDRESS":
        if len(args) < 2 or len(args) > 5:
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

        row_number_value = to_formula_number(scalar_arg(0))
        column_number_value = to_formula_number(scalar_arg(1))
        if (
            row_number_value is None
            or column_number_value is None
            or not row_number_value.is_integer()
            or not column_number_value.is_integer()
        ):
            return None
        abs_num = 1
        if len(args) >= 3:
            abs_num_value = to_formula_number(scalar_arg(2))
            if abs_num_value is None or not abs_num_value.is_integer():
                return None
            abs_num = int(abs_num_value)
        a1_style = True
        if len(args) >= 4:
            a1_value = scalar_arg(3)
            if isinstance(a1_value, bool):
                a1_style = a1_value
            else:
                a1_number = to_formula_number(a1_value)
                if a1_number is None or not a1_number.is_integer() or int(a1_number) not in {0, 1}:
                    return None
                a1_style = bool(int(a1_number))
        sheet_text = formula_text_value(scalar_arg(4)) if len(args) == 5 else None
        return format_excel_address(
            int(row_number_value),
            int(column_number_value),
            abs_num=abs_num,
            a1_style=a1_style,
            sheet_text=sheet_text,
        )

    if normalized_function_name == "ROW":
        if not args:
            return current_row_number
        if len(args) != 1:
            return None
        bounds = bounds_for_formula_reference(
            args[0],
            current_sheet_name=current_sheet_name,
            named_ranges=named_ranges,
        )
        return None if bounds is None else bounds[1]
    if normalized_function_name == "COLUMN":
        if not args:
            return current_column_number
        if len(args) != 1:
            return None
        bounds = bounds_for_formula_reference(
            args[0],
            current_sheet_name=current_sheet_name,
            named_ranges=named_ranges,
        )
        return None if bounds is None else bounds[0]
    if len(args) != 1:
        return None
    bounds = bounds_for_formula_reference(
        args[0],
        current_sheet_name=current_sheet_name,
        named_ranges=named_ranges,
    )
    if bounds is None:
        return None
    min_col, min_row, max_col, max_row = bounds
    if normalized_function_name == "ROWS":
        return max_row - min_row + 1
    if normalized_function_name == "COLUMNS":
        return max_col - min_col + 1
    return None
