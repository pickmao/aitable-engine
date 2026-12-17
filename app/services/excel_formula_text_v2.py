from __future__ import annotations

import re
from typing import Any

from app.services.excel_formula_arithmetic_v2 import formula_bool_argument
from app.services.excel_formula_lookup_v2 import excel_wildcard_to_regex
from app.services.excel_formula_numbers_v2 import to_formula_number
from app.services.excel_formula_syntax_v2 import split_formula_args
from app.services.excel_formula_text_format_v2 import (
    format_excel_fixed_value,
    format_excel_text_value,
)
from app.services.excel_formula_values_v2 import formula_n_value, formula_text_value
from app.services.excel_named_ranges_v2 import FormulaNamedRanges


def evaluate_text_formula(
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
) -> str | None:
    args = split_formula_args(args_text)
    if not args:
        return ""

    function_name = function_name.upper()
    if function_name in {"DOLLAR", "FIXED"}:
        if len(args) < 1 or len(args) > (2 if function_name == "DOLLAR" else 3):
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
        decimals = 2
        if len(args) >= 2:
            decimals_value = scalar_resolver(
                args[1],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
            decimals_number = to_formula_number(decimals_value)
            if decimals_number is None:
                return None
            decimals = int(decimals_number)

        use_commas = True
        if function_name == "FIXED" and len(args) == 3:
            no_commas_value = scalar_resolver(
                args[2],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
            try:
                use_commas = not formula_bool_argument(no_commas_value, function_name)
            except ValueError:
                return None

        return format_excel_fixed_value(
            value,
            decimals=decimals,
            use_commas=use_commas,
            currency=function_name == "DOLLAR",
        )

    if function_name == "TEXT":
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
        format_text = scalar_resolver(
            args[1],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if value is None or not isinstance(format_text, str):
            return None
        return format_excel_text_value(value, format_text)

    if function_name == "HYPERLINK":
        if len(args) not in (1, 2):
            return None
        link_location = scalar_resolver(
            args[0],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if link_location is None:
            return None
        if len(args) == 1:
            return formula_text_value(link_location)
        friendly_name = scalar_resolver(
            args[1],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        return formula_text_value(friendly_name)

    if function_name in {"CONCAT", "CONCATENATE"}:
        values: list[Any] = []
        for arg in args:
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
        return "".join(formula_text_value(value) for value in values)

    if function_name == "TEXTJOIN":
        if len(args) < 3:
            return None
        delimiter = scalar_resolver(
            args[0],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        ignore_empty = scalar_resolver(
            args[1],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if delimiter is None or not isinstance(ignore_empty, bool):
            return None
        parts: list[str] = []
        for arg in args[2:]:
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
            for value in arg_values:
                text_value = formula_text_value(value)
                if ignore_empty and not text_value:
                    continue
                parts.append(text_value)
        return formula_text_value(delimiter).join(parts)

    return None


def evaluate_text_transform_formula(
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
) -> str | int | bool | None:
    args = split_formula_args(args_text)
    function_name = function_name.upper()
    if function_name in {"LEN", "TRIM", "UPPER", "LOWER", "PROPER", "CLEAN", "CHAR", "CODE", "UNICODE", "UNICHAR", "T", "N"} and len(args) != 1:
        return None
    if function_name == "REPT" and len(args) != 2:
        return None
    if function_name in {"LEFT", "RIGHT"} and len(args) not in (1, 2):
        return None
    if function_name == "MID" and len(args) != 3:
        return None
    if function_name == "SUBSTITUTE" and len(args) not in (3, 4):
        return None
    if function_name == "REPLACE" and len(args) != 4:
        return None
    if function_name in {"TEXTBEFORE", "TEXTAFTER"} and len(args) not in (2, 3, 4, 5, 6):
        return None
    if function_name == "EXACT" and len(args) != 2:
        return None
    if function_name in {"SEARCH", "FIND"} and len(args) not in (2, 3):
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

    value = scalar_arg(0)
    text = formula_text_value(value)
    if function_name == "N":
        return formula_n_value(value)
    if function_name == "T":
        return value if isinstance(value, str) else ""
    if function_name == "LEN":
        return len(text)
    if function_name == "TRIM":
        return " ".join(text.strip().split())
    if function_name == "UPPER":
        return text.upper()
    if function_name == "LOWER":
        return text.lower()
    if function_name == "PROPER":
        return text.title()
    if function_name == "CLEAN":
        return "".join(char for char in text if ord(char) >= 32)
    if function_name == "CHAR":
        code_number = to_formula_number(scalar_arg(0))
        if code_number is None:
            return None
        code_point = int(code_number)
        if code_point < 1 or code_point > 255:
            return None
        return chr(code_point)
    if function_name == "UNICHAR":
        code_number = to_formula_number(scalar_arg(0))
        if code_number is None:
            return None
        code_point = int(code_number)
        if code_point < 1 or code_point > 0x10FFFF or 0xD800 <= code_point <= 0xDFFF:
            return None
        return chr(code_point)
    if function_name in {"CODE", "UNICODE"}:
        if not text:
            return None
        return ord(text[0])
    if function_name == "REPT":
        repeat_number = to_formula_number(scalar_arg(1))
        if repeat_number is None:
            return None
        repeat_count = int(repeat_number)
        if repeat_count < 0 or len(text) * repeat_count > 32767:
            return None
        return text * repeat_count
    if function_name == "SUBSTITUTE":
        old_text = formula_text_value(scalar_arg(1))
        if not old_text:
            return None
        new_text = formula_text_value(scalar_arg(2))
        if len(args) == 3:
            return text.replace(old_text, new_text)
        instance_number = to_formula_number(scalar_arg(3))
        if instance_number is None or instance_number < 1:
            return None
        target_instance = int(instance_number)
        start_index = -1
        search_from = 0
        for _ in range(target_instance):
            start_index = text.find(old_text, search_from)
            if start_index < 0:
                return text
            search_from = start_index + len(old_text)
        return f"{text[:start_index]}{new_text}{text[start_index + len(old_text):]}"
    if function_name == "REPLACE":
        start_number = to_formula_number(scalar_arg(1))
        count_number = to_formula_number(scalar_arg(2))
        if start_number is None or count_number is None or start_number < 1 or count_number < 0:
            return None
        start_index = min(int(start_number) - 1, len(text))
        count = int(count_number)
        new_text = formula_text_value(scalar_arg(3))
        return f"{text[:start_index]}{new_text}{text[start_index + count:]}"
    if function_name in {"TEXTBEFORE", "TEXTAFTER"}:
        delimiter = formula_text_value(scalar_arg(1))
        if not delimiter:
            return None
        instance_number = 1
        if len(args) >= 3:
            instance_value = to_formula_number(scalar_arg(2))
            if instance_value is None or not instance_value.is_integer() or instance_value == 0:
                return None
            instance_number = int(instance_value)
        match_case = True
        if len(args) >= 4:
            match_mode_value = to_formula_number(scalar_arg(3))
            if match_mode_value is None or not match_mode_value.is_integer() or int(match_mode_value) not in {0, 1}:
                return None
            match_case = int(match_mode_value) == 0
        match_end = False
        if len(args) >= 5:
            match_end_value = to_formula_number(scalar_arg(4))
            if match_end_value is None or not match_end_value.is_integer() or int(match_end_value) not in {0, 1}:
                return None
            match_end = int(match_end_value) == 1
        if_not_found = formula_text_value(scalar_arg(5)) if len(args) == 6 else None
        delimiter_index = text_delimiter_index(
            text,
            delimiter,
            instance_number=instance_number,
            match_case=match_case,
        )
        if delimiter_index is None:
            if if_not_found is not None:
                return if_not_found
            if not match_end:
                return None
            return text if function_name == "TEXTBEFORE" else ""
        if function_name == "TEXTBEFORE":
            return text[:delimiter_index]
        return text[delimiter_index + len(delimiter):]
    if function_name == "EXACT":
        return text == formula_text_value(scalar_arg(1))
    if function_name in {"SEARCH", "FIND"}:
        needle = text
        haystack = formula_text_value(scalar_arg(1))
        start_index = 0
        if len(args) == 3:
            start_number = to_formula_number(scalar_arg(2))
            if start_number is None or start_number < 1:
                return None
            start_index = int(start_number) - 1
        if start_index > len(haystack) or not needle:
            return None
        if function_name == "SEARCH":
            match = re.search(
                excel_wildcard_to_regex(needle, anchored=False),
                haystack[start_index:],
                re.IGNORECASE,
            )
            found_index = -1 if match is None else start_index + match.start()
        else:
            found_index = haystack.find(needle, start_index)
        return None if found_index < 0 else found_index + 1

    count = 1
    if len(args) >= 2:
        count_number = to_formula_number(scalar_arg(1))
        if count_number is None:
            return None
        count = max(0, int(count_number))
    if function_name == "LEFT":
        return text[:count]
    if function_name == "RIGHT":
        return text[-count:] if count else ""

    start_number = to_formula_number(scalar_arg(1))
    count_number = to_formula_number(scalar_arg(2))
    if start_number is None or count_number is None:
        return None
    start_index = max(0, int(start_number) - 1)
    count = max(0, int(count_number))
    return text[start_index:start_index + count]

def text_delimiter_index(
    text: str,
    delimiter: str,
    *,
    instance_number: int,
    match_case: bool,
) -> int | None:
    if not delimiter or instance_number == 0:
        return None
    haystack = text if match_case else text.lower()
    needle = delimiter if match_case else delimiter.lower()
    if instance_number > 0:
        search_from = 0
        found_index = -1
        for _ in range(instance_number):
            found_index = haystack.find(needle, search_from)
            if found_index < 0:
                return None
            search_from = found_index + len(needle)
        return found_index

    search_until = len(haystack)
    found_index = -1
    for _ in range(abs(instance_number)):
        found_index = haystack.rfind(needle, 0, search_until)
        if found_index < 0:
            return None
        search_until = found_index
    return found_index
