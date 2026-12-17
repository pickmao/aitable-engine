from __future__ import annotations

import math
import re
from typing import Any

from app.services.excel_formula_lookup_v2 import (
    excel_pattern_uses_wildcard as _excel_pattern_uses_wildcard,
    excel_wildcard_to_regex as _excel_wildcard_to_regex,
    lookup_equal as _formula_lookup_equal,
)
from app.services.excel_formula_numbers_v2 import (
    normalize_formula_number as _normalize_formula_number,
    to_formula_a_number as _to_formula_a_number,
    to_formula_number as _to_formula_number,
)
from app.services.excel_formula_statistics_v2 import (
    kurt_sample as _kurt_sample,
    mode_single as _mode_single,
    percent_rank as _percent_rank,
    percentile_exc as _percentile_exc,
    percentile_inc as _percentile_inc,
    skew_population as _skew_population,
    skew_sample as _skew_sample,
    trimmean as _trimmean,
)
from app.services.excel_formula_syntax_v2 import split_formula_args as _split_formula_args


def evaluate_subtotal_formula(
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> int | float | None:
    args = _split_formula_args(args_text)
    if len(args) < 2:
        return None

    function_num_value = scalar_resolver(
        args[0],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    function_num = _to_formula_number(function_num_value)
    if function_num is None or not function_num.is_integer():
        return None
    function_code = int(function_num)
    if 101 <= function_code <= 111:
        function_code -= 100

    supported_functions = {
        1: "AVERAGE",
        2: "COUNT",
        3: "COUNTA",
        4: "MAX",
        5: "MIN",
        6: "PRODUCT",
        7: "STDEV.S",
        8: "STDEV.P",
        9: "SUM",
        10: "VAR.S",
        11: "VAR.P",
    }
    aggregate_function = supported_functions.get(function_code)
    if aggregate_function is None:
        return None

    values: list[Any] = []
    for arg in args[1:]:
        arg_values = values_resolver(
            arg,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if arg_values is None:
            return None
        values.extend(arg_values)

    if aggregate_function == "COUNTA":
        return sum(1 for value in values if value is not None and value != "")

    numbers = [number for value in values if (number := _to_formula_number(value)) is not None]
    if aggregate_function == "COUNT":
        return len(numbers)
    if not numbers:
        return 0 if aggregate_function in {"SUM", "PRODUCT"} else None
    if aggregate_function == "SUM":
        return _normalize_formula_number(sum(numbers))
    if aggregate_function == "AVERAGE":
        return _normalize_formula_number(sum(numbers) / len(numbers))
    if aggregate_function == "MIN":
        return _normalize_formula_number(min(numbers))
    if aggregate_function == "MAX":
        return _normalize_formula_number(max(numbers))
    if aggregate_function == "PRODUCT":
        result = 1.0
        for number in numbers:
            result *= number
        return _normalize_formula_number(result)
    if aggregate_function in {"STDEV.P", "STDEV.S", "VAR.P", "VAR.S"}:
        is_sample = aggregate_function.endswith(".S")
        if is_sample and len(numbers) < 2:
            return None
        mean = sum(numbers) / len(numbers)
        denominator = len(numbers) - 1 if is_sample else len(numbers)
        variance = sum((number - mean) ** 2 for number in numbers) / denominator
        if aggregate_function.startswith("STDEV"):
            return _normalize_formula_number(math.sqrt(variance))
        return _normalize_formula_number(variance)
    return None


def evaluate_aggregate_function_result(
    aggregate_function: str,
    values: list[Any],
    *,
    rank_or_percentile: Any = None,
) -> int | float | None:
    if aggregate_function == "COUNTA":
        return sum(1 for value in values if value is not None and value != "")

    numbers = [number for value in values if (number := _to_formula_number(value)) is not None]
    if aggregate_function == "COUNT":
        return len(numbers)
    if not numbers:
        return 0 if aggregate_function in {"SUM", "PRODUCT"} else None
    if aggregate_function == "SUM":
        return _normalize_formula_number(sum(numbers))
    if aggregate_function == "AVERAGE":
        return _normalize_formula_number(sum(numbers) / len(numbers))
    if aggregate_function == "MIN":
        return _normalize_formula_number(min(numbers))
    if aggregate_function == "MAX":
        return _normalize_formula_number(max(numbers))
    if aggregate_function == "PRODUCT":
        result = 1.0
        for number in numbers:
            result *= number
        return _normalize_formula_number(result)
    if aggregate_function == "MEDIAN":
        ordered = sorted(numbers)
        midpoint = len(ordered) // 2
        if len(ordered) % 2:
            return _normalize_formula_number(ordered[midpoint])
        return _normalize_formula_number((ordered[midpoint - 1] + ordered[midpoint]) / 2)
    if aggregate_function == "MODE.SNGL":
        mode_result = _mode_single(numbers)
        return None if mode_result is None else _normalize_formula_number(mode_result)
    if aggregate_function in {"LARGE", "SMALL"}:
        rank_number = _to_formula_number(rank_or_percentile)
        if rank_number is None or not rank_number.is_integer():
            return None
        rank_index = int(rank_number) - 1
        if rank_index < 0 or rank_index >= len(numbers):
            return None
        ordered = sorted(numbers, reverse=aggregate_function == "LARGE")
        return _normalize_formula_number(ordered[rank_index])
    if aggregate_function in {"PERCENTILE.INC", "PERCENTILE.EXC", "QUARTILE.INC", "QUARTILE.EXC"}:
        percentile_number = _to_formula_number(rank_or_percentile)
        if percentile_number is None:
            return None
        if aggregate_function == "QUARTILE.INC":
            if not percentile_number.is_integer() or percentile_number < 0 or percentile_number > 4:
                return None
            percentile_number = percentile_number / 4
        elif aggregate_function == "QUARTILE.EXC":
            if not percentile_number.is_integer() or percentile_number < 1 or percentile_number > 3:
                return None
            percentile_number = percentile_number / 4
        percentile_func = _percentile_exc if aggregate_function.endswith(".EXC") else _percentile_inc
        percentile_result = percentile_func(numbers, percentile_number)
        return None if percentile_result is None else _normalize_formula_number(percentile_result)
    if aggregate_function in {"STDEV.P", "STDEV.S", "VAR.P", "VAR.S"}:
        is_sample = aggregate_function.endswith(".S")
        if is_sample and len(numbers) < 2:
            return None
        mean = sum(numbers) / len(numbers)
        denominator = len(numbers) - 1 if is_sample else len(numbers)
        variance = sum((number - mean) ** 2 for number in numbers) / denominator
        if aggregate_function.startswith("STDEV"):
            return _normalize_formula_number(math.sqrt(variance))
        return _normalize_formula_number(variance)
    return None


def evaluate_aggregate_options_formula(
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> int | float | None:
    args = _split_formula_args(args_text)
    if len(args) < 3:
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

    function_num = _to_formula_number(scalar_arg(0))
    options = _to_formula_number(scalar_arg(1))
    if function_num is None or options is None or not function_num.is_integer() or not options.is_integer():
        return None
    option_code = int(options)
    if option_code < 0 or option_code > 7:
        return None

    supported_functions = {
        1: "AVERAGE",
        2: "COUNT",
        3: "COUNTA",
        4: "MAX",
        5: "MIN",
        6: "PRODUCT",
        7: "STDEV.S",
        8: "STDEV.P",
        9: "SUM",
        10: "VAR.S",
        11: "VAR.P",
        12: "MEDIAN",
        13: "MODE.SNGL",
        14: "LARGE",
        15: "SMALL",
        16: "PERCENTILE.INC",
        17: "QUARTILE.INC",
        18: "PERCENTILE.EXC",
        19: "QUARTILE.EXC",
    }
    aggregate_function = supported_functions.get(int(function_num))
    if aggregate_function is None:
        return None

    needs_rank_or_percentile = aggregate_function in {
        "LARGE",
        "SMALL",
        "PERCENTILE.INC",
        "PERCENTILE.EXC",
        "QUARTILE.INC",
        "QUARTILE.EXC",
    }
    value_args = args[2:-1] if needs_rank_or_percentile else args[2:]
    if not value_args:
        return None

    values: list[Any] = []
    for arg in value_args:
        arg_values = values_resolver(
            arg,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if arg_values is None:
            return None
        values.extend(arg_values)

    rank_or_percentile = scalar_arg(len(args) - 1) if needs_rank_or_percentile else None
    return evaluate_aggregate_function_result(
        aggregate_function,
        values,
        rank_or_percentile=rank_or_percentile,
    )


def evaluate_rank_formula(
    function_name: str,
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> int | float | None:
    args = _split_formula_args(args_text)
    if len(args) not in (2, 3):
        return None
    target_value = scalar_resolver(
        args[0],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    target_number = _to_formula_number(target_value)
    values = values_resolver(
        args[1],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if target_number is None or values is None:
        return None
    numbers = [number for value in values if (number := _to_formula_number(value)) is not None]
    if not numbers or not any(number == target_number for number in numbers):
        return None

    order = 0
    if len(args) == 3:
        order_value = scalar_resolver(
            args[2],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        order_number = _to_formula_number(order_value)
        if order_number is None:
            return None
        order = int(order_number)
    rank = 1 + sum(1 for number in numbers if number > target_number) if order == 0 else 1 + sum(
        1 for number in numbers if number < target_number
    )
    if function_name.upper() != "RANK.AVG":
        return rank
    tie_count = sum(1 for number in numbers if number == target_number)
    return _normalize_formula_number(rank + (tie_count - 1) / 2)


def evaluate_percent_rank_formula(
    function_name: str,
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> int | float | None:
    args = _split_formula_args(args_text)
    if len(args) not in (2, 3):
        return None
    values = values_resolver(
        args[0],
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
    numbers = [number for value in values if (number := _to_formula_number(value)) is not None]
    x_number = _to_formula_number(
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
    if x_number is None:
        return None
    significance = 3
    if len(args) == 3:
        significance_number = _to_formula_number(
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
        if significance_number is None or not significance_number.is_integer():
            return None
        significance = int(significance_number)
    percent_rank = _percent_rank(
        numbers,
        x_number,
        exclusive=function_name.upper().endswith(".EXC"),
        significance=significance,
    )
    return None if percent_rank is None else _normalize_formula_number(percent_rank)


def formula_criteria_matches(value: Any, criteria: Any) -> bool:
    if isinstance(criteria, str):
        criteria_text = criteria.strip()
        criteria_match = re.match(r"^(>=|<=|<>|>|<|=)(.*)$", criteria_text)
        if criteria_match:
            operator_text, operand_text = criteria_match.groups()
            operand_text = operand_text.strip()
            operand_number = _to_formula_number(operand_text)
            value_number = _to_formula_number(value)
            if operand_number is not None and value_number is not None:
                if operator_text == ">=":
                    return value_number >= operand_number
                if operator_text == "<=":
                    return value_number <= operand_number
                if operator_text == ">":
                    return value_number > operand_number
                if operator_text == "<":
                    return value_number < operand_number
                if operator_text == "=":
                    return value_number == operand_number
                if operator_text == "<>":
                    return value_number != operand_number
            if operator_text in {"=", "<>"} and _excel_pattern_uses_wildcard(operand_text):
                wildcard_matches = bool(
                    re.match(_excel_wildcard_to_regex(operand_text), str(value).strip(), re.IGNORECASE)
                )
                return wildcard_matches if operator_text == "=" else not wildcard_matches
            if operator_text == "=":
                return _formula_lookup_equal(value, operand_text)
            if operator_text == "<>":
                return not _formula_lookup_equal(value, operand_text)
            return False
        if _excel_pattern_uses_wildcard(criteria_text):
            return bool(re.match(_excel_wildcard_to_regex(criteria_text), str(value).strip(), re.IGNORECASE))
    return _formula_lookup_equal(value, criteria)


def evaluate_conditional_aggregate_formula(
    function_name: str,
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> int | float | None:
    args = _split_formula_args(args_text)
    function_name = function_name.upper()
    if function_name == "COUNTIF" and len(args) != 2:
        return None
    if function_name in {"SUMIF", "AVERAGEIF"} and len(args) not in (2, 3):
        return None

    criteria_values = values_resolver(
        args[0],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if criteria_values is None:
        return None

    criteria = scalar_resolver(
        args[1],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if criteria is None:
        return None

    matched_indexes = [
        index
        for index, value in enumerate(criteria_values)
        if formula_criteria_matches(value, criteria)
    ]
    if function_name == "COUNTIF":
        return len(matched_indexes)

    aggregate_values = criteria_values
    if len(args) == 3:
        resolved_aggregate_values = values_resolver(
            args[2],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if resolved_aggregate_values is None:
            return None
        aggregate_values = resolved_aggregate_values
    if len(aggregate_values) != len(criteria_values):
        return None

    numbers: list[float] = []
    for index in matched_indexes:
        number = _to_formula_number(aggregate_values[index])
        if number is not None:
            numbers.append(number)
    if function_name == "AVERAGEIF":
        if not numbers:
            return None
        return _normalize_formula_number(sum(numbers) / len(numbers))
    total = sum(numbers)
    return _normalize_formula_number(total)


def evaluate_multi_conditional_aggregate_formula(
    function_name: str,
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> int | float | None:
    args = _split_formula_args(args_text)
    function_name = function_name.upper()
    if function_name == "COUNTIFS":
        if len(args) < 2 or len(args) % 2 != 0:
            return None
        aggregate_values: list[Any] | None = None
        condition_args = args
    else:
        if len(args) < 3 or len(args[1:]) % 2 != 0:
            return None
        aggregate_values = values_resolver(
            args[0],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if aggregate_values is None:
            return None
        condition_args = args[1:]

    condition_ranges: list[list[Any]] = []
    criteria_values: list[Any] = []
    for index in range(0, len(condition_args), 2):
        values = values_resolver(
            condition_args[index],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        criteria = scalar_resolver(
            condition_args[index + 1],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if values is None or criteria is None:
            return None
        condition_ranges.append(values)
        criteria_values.append(criteria)

    if not condition_ranges:
        return None
    row_count = len(condition_ranges[0])
    if any(len(values) != row_count for values in condition_ranges):
        return None
    if aggregate_values is not None and len(aggregate_values) != row_count:
        return None

    matched_indexes: list[int] = []
    for row_index in range(row_count):
        if all(
            formula_criteria_matches(condition_ranges[condition_index][row_index], criteria_values[condition_index])
            for condition_index in range(len(condition_ranges))
        ):
            matched_indexes.append(row_index)

    if function_name == "COUNTIFS":
        return len(matched_indexes)

    assert aggregate_values is not None
    numbers = [
        number
        for index in matched_indexes
        if (number := _to_formula_number(aggregate_values[index])) is not None
    ]
    if function_name == "AVERAGEIFS":
        if not numbers:
            return None
        return _normalize_formula_number(sum(numbers) / len(numbers))
    if function_name == "MINIFS":
        if not numbers:
            return None
        return _normalize_formula_number(min(numbers))
    if function_name == "MAXIFS":
        if not numbers:
            return None
        return _normalize_formula_number(max(numbers))
    return _normalize_formula_number(sum(numbers))

def evaluate_standard_aggregate_formula(
    function_name: str,
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    reference_values_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: Any = None,
) -> int | float | None:
    normalized_function_name = function_name.upper()
    aggregate_args = _split_formula_args(args_text)
    ranked_aggregate_functions = {
        "LARGE",
        "SMALL",
        "PERCENTILE.INC",
        "PERCENTILE.EXC",
        "QUARTILE.INC",
        "QUARTILE.EXC",
        "TRIMMEAN",
    }
    value_args = aggregate_args[:1] if normalized_function_name in ranked_aggregate_functions else aggregate_args
    values: list[Any] = []
    for arg in value_args:
        if re.match(r"^(OFFSET|INDIRECT)\((.*)\)$", arg.strip(), re.IGNORECASE):
            referenced_values = values_resolver(
                arg,
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
        else:
            referenced_values = reference_values_resolver(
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
            values.extend(referenced_values)
            continue
        if normalized_function_name in {"AVERAGEA", "MINA", "MAXA", "COUNTA", "COUNTBLANK"}:
            values.append(
                scalar_resolver(
                    arg,
                    evaluated_rows=evaluated_rows,
                    current_row_values=current_row_values,
                    data_rows=data_rows,
                    current_row_number=current_row_number,
                    current_sheet_name=current_sheet_name,
                    workbook_data_rows=workbook_data_rows,
                    named_ranges=named_ranges,
                )
            )
            continue
        number = _to_formula_number(arg)
        if number is None:
            return None
        values.append(number)

    if normalized_function_name == "COUNTA":
        return sum(1 for value in values if value is not None and value != "")
    if normalized_function_name == "COUNTBLANK":
        return sum(1 for value in values if value is None or value == "")

    if normalized_function_name in {"AVERAGEA", "MINA", "MAXA"}:
        a_numbers = [number for value in values if (number := _to_formula_a_number(value)) is not None]
        if not a_numbers:
            return None
        if normalized_function_name == "AVERAGEA":
            return _normalize_formula_number(sum(a_numbers) / len(a_numbers))
        if normalized_function_name == "MINA":
            return _normalize_formula_number(min(a_numbers))
        return _normalize_formula_number(max(a_numbers))

    numbers = [number for value in values if (number := _to_formula_number(value)) is not None]
    if normalized_function_name == "COUNT":
        return len(numbers)
    if not numbers:
        return 0 if normalized_function_name in {"SUM", "SUMSQ", "PRODUCT"} else None
    if normalized_function_name == "SUM":
        return _normalize_formula_number(sum(numbers))
    if normalized_function_name == "SUMSQ":
        return _normalize_formula_number(sum(number * number for number in numbers))
    if normalized_function_name in {"AVEDEV", "DEVSQ"}:
        mean = sum(numbers) / len(numbers)
        if normalized_function_name == "AVEDEV":
            return _normalize_formula_number(sum(abs(number - mean) for number in numbers) / len(numbers))
        return _normalize_formula_number(sum((number - mean) ** 2 for number in numbers))
    if normalized_function_name in {"GEOMEAN", "HARMEAN"}:
        if any(number <= 0 for number in numbers):
            return None
        if normalized_function_name == "GEOMEAN":
            return _normalize_formula_number(math.prod(numbers) ** (1 / len(numbers)))
        return _normalize_formula_number(len(numbers) / sum(1 / number for number in numbers))
    if normalized_function_name == "AVERAGE":
        return _normalize_formula_number(sum(numbers) / len(numbers))
    if normalized_function_name == "MIN":
        return _normalize_formula_number(min(numbers))
    if normalized_function_name == "MAX":
        return _normalize_formula_number(max(numbers))
    if normalized_function_name == "PRODUCT":
        result = 1.0
        for number in numbers:
            result *= number
        return _normalize_formula_number(result)
    if normalized_function_name == "MEDIAN":
        ordered = sorted(numbers)
        midpoint = len(ordered) // 2
        if len(ordered) % 2:
            return _normalize_formula_number(ordered[midpoint])
        return _normalize_formula_number((ordered[midpoint - 1] + ordered[midpoint]) / 2)
    if normalized_function_name in {"MODE", "MODE.SNGL"}:
        mode_result = _mode_single(numbers)
        return None if mode_result is None else _normalize_formula_number(mode_result)
    if normalized_function_name == "TRIMMEAN":
        if len(aggregate_args) != 2:
            return None
        percent_value = scalar_resolver(
            aggregate_args[1],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        percent_number = _to_formula_number(percent_value)
        if percent_number is None:
            return None
        trimmean_result = _trimmean(numbers, percent_number)
        return None if trimmean_result is None else _normalize_formula_number(trimmean_result)
    if normalized_function_name in {"SKEW", "SKEW.P"}:
        skew_result = _skew_population(numbers) if normalized_function_name == "SKEW.P" else _skew_sample(numbers)
        return None if skew_result is None else _normalize_formula_number(skew_result)
    if normalized_function_name == "KURT":
        kurt_result = _kurt_sample(numbers)
        return None if kurt_result is None else _normalize_formula_number(kurt_result)
    if normalized_function_name in {"LARGE", "SMALL"}:
        if len(aggregate_args) != 2:
            return None
        rank_value = scalar_resolver(
            aggregate_args[1],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        rank_number = _to_formula_number(rank_value)
        if rank_number is None or not rank_number.is_integer():
            return None
        rank_index = int(rank_number) - 1
        if rank_index < 0 or rank_index >= len(numbers):
            return None
        ordered = sorted(numbers, reverse=normalized_function_name == "LARGE")
        return _normalize_formula_number(ordered[rank_index])
    if normalized_function_name in {"PERCENTILE.INC", "PERCENTILE.EXC", "QUARTILE.INC", "QUARTILE.EXC"}:
        if len(aggregate_args) != 2:
            return None
        percentile_value = scalar_resolver(
            aggregate_args[1],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        percentile_number = _to_formula_number(percentile_value)
        if percentile_number is None:
            return None
        if normalized_function_name == "QUARTILE.INC":
            if not percentile_number.is_integer() or percentile_number < 0 or percentile_number > 4:
                return None
            percentile_number = percentile_number / 4
        elif normalized_function_name == "QUARTILE.EXC":
            if not percentile_number.is_integer() or percentile_number < 1 or percentile_number > 3:
                return None
            percentile_number = percentile_number / 4
        percentile_func = _percentile_exc if normalized_function_name.endswith(".EXC") else _percentile_inc
        percentile_result = percentile_func(numbers, percentile_number)
        return None if percentile_result is None else _normalize_formula_number(percentile_result)
    if normalized_function_name in {"STDEV.P", "STDEV.S", "VAR.P", "VAR.S"}:
        is_sample = normalized_function_name.endswith(".S")
        if is_sample and len(numbers) < 2:
            return None
        mean = sum(numbers) / len(numbers)
        denominator = len(numbers) - 1 if is_sample else len(numbers)
        variance = sum((number - mean) ** 2 for number in numbers) / denominator
        if normalized_function_name.startswith("VAR."):
            return _normalize_formula_number(variance)
        return _normalize_formula_number(math.sqrt(variance))
