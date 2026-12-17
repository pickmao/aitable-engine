from __future__ import annotations

import math
from typing import Any

from app.services.excel_formula_lookup_v2 import (
    approximate_match_index,
    exact_lookup_matches,
    exact_match_index_with_search,
    excel_pattern_uses_wildcard,
    lookup_equal,
    next_larger_match_index,
    vlookup_mode_arg,
    wildcard_match_index,
)
from app.services.excel_formula_numbers_v2 import normalize_formula_number, to_formula_number
from app.services.excel_formula_syntax_v2 import split_formula_args
from app.services.excel_named_ranges_v2 import FormulaNamedRanges


def evaluate_vlookup_formula(
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    matrix_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> Any:
    args = split_formula_args(args_text)
    if len(args) not in (3, 4):
        return None
    lookup_mode = vlookup_mode_arg(args[3] if len(args) == 4 else None)
    if lookup_mode is None:
        return None

    lookup_value = scalar_resolver(
        args[0],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if lookup_value is None:
        return None

    table = matrix_resolver(
        args[1],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if not table:
        return None

    col_index_number = to_formula_number(args[2])
    if col_index_number is None or not col_index_number.is_integer():
        return None
    col_index = int(col_index_number)
    if col_index < 1:
        return None

    for row in table:
        if col_index > len(row):
            return None
        if row and exact_lookup_matches(
            lookup_value,
            row[0],
            allow_wildcard=lookup_mode != "approximate",
        ):
            return row[col_index - 1]
    if lookup_mode != "approximate":
        return None

    best_index = approximate_match_index([row[0] if row else None for row in table], lookup_value)
    if best_index is None:
        return None
    row = table[best_index]
    if col_index > len(row):
        return None
    return row[col_index - 1]


def evaluate_hlookup_formula(
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    matrix_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> Any:
    args = split_formula_args(args_text)
    if len(args) not in (3, 4):
        return None
    lookup_mode = vlookup_mode_arg(args[3] if len(args) == 4 else None)
    if lookup_mode is None:
        return None

    lookup_value = scalar_resolver(
        args[0],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if lookup_value is None:
        return None

    table = matrix_resolver(
        args[1],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if not table:
        return None

    row_index_number = to_formula_number(args[2])
    if row_index_number is None or not row_index_number.is_integer():
        return None
    row_index = int(row_index_number) - 1
    if row_index < 0 or row_index >= len(table):
        return None

    header = table[0]
    for col_index, value in enumerate(header):
        if exact_lookup_matches(
            lookup_value,
            value,
            allow_wildcard=lookup_mode != "approximate",
        ):
            if col_index >= len(table[row_index]):
                return None
            return table[row_index][col_index]
    if lookup_mode != "approximate":
        return None

    col_index = approximate_match_index(header, lookup_value)
    if col_index is None or col_index >= len(table[row_index]):
        return None
    return table[row_index][col_index]


def evaluate_xlookup_formula(
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    matrix_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> Any:
    args = split_formula_args(args_text, keep_empty=True)
    if len(args) not in (3, 4, 5, 6):
        return None

    lookup_value = scalar_resolver(
        args[0],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    lookup_values = values_resolver(
        args[1],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    return_values = values_resolver(
        args[2],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if lookup_value is None or not lookup_values or not return_values or len(lookup_values) != len(return_values):
        return None

    if_not_found = None
    if len(args) >= 4:
        if_not_found = scalar_resolver(
            args[3],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    match_mode = 0
    if len(args) >= 5:
        match_mode_number = to_formula_number(
            scalar_resolver(
                args[4],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
        )
        if match_mode_number is None:
            return None
        match_mode = int(match_mode_number)

    if match_mode not in {-1, 0, 1, 2}:
        return None

    search_mode = 1
    if len(args) == 6:
        search_mode_number = to_formula_number(
            scalar_resolver(
                args[5],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
        )
        if search_mode_number is None or int(search_mode_number) not in {1, -1, 2, -2}:
            return None
        search_mode = int(search_mode_number)

    match_index = None
    if match_mode == 2:
        match_index = wildcard_match_index(lookup_values, lookup_value, search_mode=search_mode)
    else:
        match_index = exact_match_index_with_search(lookup_values, lookup_value, search_mode=search_mode)
    if match_index is None and match_mode == -1:
        match_index = approximate_match_index(lookup_values, lookup_value)
    if match_index is None and match_mode == 1:
        match_index = next_larger_match_index(lookup_values, lookup_value)
    if match_index is None:
        return if_not_found
    return return_values[match_index]


def evaluate_xmatch_formula(
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    matrix_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> int | None:
    args = split_formula_args(args_text, keep_empty=True)
    if len(args) not in (2, 3, 4):
        return None

    lookup_value = scalar_resolver(
        args[0],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    lookup_values = values_resolver(
        args[1],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if lookup_value is None or not lookup_values:
        return None

    match_mode = 0
    if len(args) >= 3 and args[2].strip():
        match_mode_number = to_formula_number(
            scalar_resolver(
                args[2],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
        )
        if match_mode_number is None:
            return None
        match_mode = int(match_mode_number)
    if match_mode not in {-1, 0, 1, 2}:
        return None

    search_mode = 1
    if len(args) == 4 and args[3].strip():
        search_mode_number = to_formula_number(
            scalar_resolver(
                args[3],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
        )
        if search_mode_number is None or int(search_mode_number) not in {1, -1, 2, -2}:
            return None
        search_mode = int(search_mode_number)

    if match_mode == 2:
        match_index = wildcard_match_index(lookup_values, lookup_value, search_mode=search_mode)
    else:
        match_index = exact_match_index_with_search(lookup_values, lookup_value, search_mode=search_mode)
    if match_index is None and match_mode == -1:
        match_index = approximate_match_index(lookup_values, lookup_value)
    if match_index is None and match_mode == 1:
        match_index = next_larger_match_index(lookup_values, lookup_value)
    return None if match_index is None else match_index + 1


def evaluate_lookup_formula(
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    matrix_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> Any:
    args = split_formula_args(args_text)
    if len(args) not in (2, 3):
        return None
    lookup_value = scalar_resolver(
        args[0],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if lookup_value is None:
        return None

    if len(args) == 2:
        lookup_matrix = matrix_resolver(
            args[1],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if lookup_matrix and lookup_matrix[0]:
            row_count = len(lookup_matrix)
            column_count = len(lookup_matrix[0])
            if row_count > 1 and column_count > 1:
                if column_count > row_count:
                    lookup_values = lookup_matrix[0]
                    result_values = lookup_matrix[-1]
                else:
                    lookup_values = [row[0] for row in lookup_matrix]
                    result_values = [row[-1] for row in lookup_matrix]
                match_index = approximate_match_index(lookup_values, lookup_value)
                return None if match_index is None else result_values[match_index]

    lookup_values = values_resolver(
        args[1],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if not lookup_values:
        return None
    result_values = lookup_values
    if len(args) == 3:
        resolved_result_values = values_resolver(
            args[2],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if resolved_result_values is None or len(resolved_result_values) != len(lookup_values):
            return None
        result_values = resolved_result_values
    match_index = approximate_match_index(lookup_values, lookup_value)
    return None if match_index is None else result_values[match_index]


def evaluate_match_formula(
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    matrix_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> int | None:
    args = split_formula_args(args_text)
    if len(args) not in (2, 3):
        return None

    lookup_value = scalar_resolver(
        args[0],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    lookup_values = values_resolver(
        args[1],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if lookup_value is None or not lookup_values:
        return None

    match_type = 1
    if len(args) == 3:
        match_type_number = to_formula_number(
            scalar_resolver(
                args[2],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
        )
        if match_type_number is None:
            return None
        match_type = int(match_type_number)

    if match_type == 0:
        if isinstance(lookup_value, str) and excel_pattern_uses_wildcard(lookup_value):
            match_index = wildcard_match_index(lookup_values, lookup_value)
            return None if match_index is None else match_index + 1
        for index, value in enumerate(lookup_values, start=1):
            if lookup_equal(lookup_value, value):
                return index
        return None

    if match_type > 0:
        best_index = approximate_match_index(lookup_values, lookup_value)
        return None if best_index is None else best_index + 1

    best_index = approximate_match_index(lookup_values, lookup_value, ascending=False)
    return None if best_index is None else best_index + 1


def evaluate_index_formula(
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    matrix_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> Any:
    args = split_formula_args(args_text)
    if len(args) not in (2, 3):
        return None
    matrix = matrix_resolver(
        args[0],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if not matrix:
        return None

    row_number = to_formula_number(
        scalar_resolver(
            args[1],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
    )
    if row_number is None or not row_number.is_integer():
        return None
    row_index = int(row_number) - 1

    column_index = 0
    if len(args) == 3:
        column_number = to_formula_number(
            scalar_resolver(
                args[2],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
        )
        if column_number is None or not column_number.is_integer():
            return None
        column_index = int(column_number) - 1

    if row_index < 0 or row_index >= len(matrix):
        return None
    if column_index < 0 or column_index >= len(matrix[row_index]):
        return None
    return matrix[row_index][column_index]


def evaluate_sumproduct_formula(
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    matrix_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> int | float | None:
    args = split_formula_args(args_text)
    if not args:
        return None

    value_sets: list[list[Any]] = []
    for arg in args:
        values = values_resolver(
            arg,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if values is None:
            return None
        value_sets.append(values)

    expected_length = len(value_sets[0])
    if expected_length == 0 or any(len(values) != expected_length for values in value_sets):
        return None

    total = 0.0
    for index in range(expected_length):
        product = 1.0
        for values in value_sets:
            number = to_formula_number(values[index])
            product *= 0.0 if number is None else number
        total += product
    return normalize_formula_number(total)


def evaluate_relationship_stat_formula(
    function_name: str,
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    matrix_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> int | float | None:
    args = split_formula_args(args_text)
    if len(args) != 2:
        return None

    value_sets: list[list[Any]] = []
    for arg in args:
        values = values_resolver(
            arg,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if values is None:
            return None
        value_sets.append(values)

    if not value_sets[0] or len(value_sets[0]) != len(value_sets[1]):
        return None

    pairs: list[tuple[float, float]] = []
    for left_value, right_value in zip(value_sets[0], value_sets[1]):
        left_number = to_formula_number(left_value)
        right_number = to_formula_number(right_value)
        if left_number is None or right_number is None:
            continue
        pairs.append((left_number, right_number))
    normalized_function_name = function_name.upper()
    if not pairs:
        return None
    if normalized_function_name == "SUMXMY2":
        return normalize_formula_number(sum((left - right) ** 2 for left, right in pairs))
    if normalized_function_name == "SUMX2MY2":
        return normalize_formula_number(sum((left * left) - (right * right) for left, right in pairs))
    if normalized_function_name == "SUMX2PY2":
        return normalize_formula_number(sum((left * left) + (right * right) for left, right in pairs))

    mean_left = sum(left for left, _ in pairs) / len(pairs)
    mean_right = sum(right for _, right in pairs) / len(pairs)
    left_offsets = [left - mean_left for left, _ in pairs]
    right_offsets = [right - mean_right for _, right in pairs]
    covariance_numerator = sum(left * right for left, right in zip(left_offsets, right_offsets))
    if normalized_function_name in {"COVAR", "COVARIANCE.P"}:
        return normalize_formula_number(covariance_numerator / len(pairs))
    if normalized_function_name == "COVARIANCE.S":
        if len(pairs) < 2:
            return None
        return normalize_formula_number(covariance_numerator / (len(pairs) - 1))

    if len(pairs) < 2:
        return None
    left_square_sum = sum(value * value for value in left_offsets)
    right_square_sum = sum(value * value for value in right_offsets)
    if left_square_sum == 0 or right_square_sum == 0:
        return None

    correlation = covariance_numerator / math.sqrt(left_square_sum * right_square_sum)
    if normalized_function_name == "RSQ":
        return normalize_formula_number(correlation * correlation)
    return normalize_formula_number(correlation)


def evaluate_linear_regression_formula(
    function_name: str,
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    matrix_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> int | float | None:
    normalized_function_name = function_name.upper()
    args = split_formula_args(args_text)
    if normalized_function_name in {"FORECAST", "FORECAST.LINEAR"}:
        if len(args) != 3:
            return None
        x_value = scalar_resolver(
            args[0],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        forecast_x = to_formula_number(x_value)
        if forecast_x is None:
            return None
        value_args = args[1:]
    else:
        if len(args) != 2:
            return None
        forecast_x = None
        value_args = args

    value_sets: list[list[Any]] = []
    for arg in value_args:
        values = values_resolver(
            arg,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if values is None:
            return None
        value_sets.append(values)

    if not value_sets[0] or len(value_sets[0]) != len(value_sets[1]):
        return None

    pairs: list[tuple[float, float]] = []
    for known_y_value, known_x_value in zip(value_sets[0], value_sets[1]):
        known_y_number = to_formula_number(known_y_value)
        known_x_number = to_formula_number(known_x_value)
        if known_y_number is None or known_x_number is None:
            continue
        pairs.append((known_y_number, known_x_number))
    if len(pairs) < 2:
        return None

    mean_y = sum(known_y for known_y, _ in pairs) / len(pairs)
    mean_x = sum(known_x for _, known_x in pairs) / len(pairs)
    x_offsets = [known_x - mean_x for _, known_x in pairs]
    y_offsets = [known_y - mean_y for known_y, _ in pairs]
    x_square_sum = sum(value * value for value in x_offsets)
    if x_square_sum == 0:
        return None

    slope = sum(x_offset * y_offset for x_offset, y_offset in zip(x_offsets, y_offsets)) / x_square_sum
    intercept = mean_y - slope * mean_x
    if normalized_function_name == "SLOPE":
        return normalize_formula_number(slope)
    if normalized_function_name == "INTERCEPT":
        return normalize_formula_number(intercept)
    if normalized_function_name == "STEYX":
        if len(pairs) < 3:
            return None
        residual_square_sum = sum(
            (known_y - (intercept + slope * known_x)) ** 2 for known_y, known_x in pairs
        )
        return normalize_formula_number(math.sqrt(residual_square_sum / (len(pairs) - 2)))
    if forecast_x is None:
        return None
    return normalize_formula_number(intercept + slope * forecast_x)
