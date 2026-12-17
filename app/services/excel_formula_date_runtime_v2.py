from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from app.services.excel_formula_dates_v2 import (
    add_months_to_date,
    formula_datedif,
    formula_days360,
    formula_networkdays,
    formula_now,
    formula_today,
    formula_weeknum,
    formula_workday,
    formula_yearfrac,
    to_formula_date,
    weekend_days_from_code,
)
from app.services.excel_formula_datetime_values_v2 import time_from_formula_value
from app.services.excel_formula_numbers_v2 import normalize_formula_number, to_formula_number
from app.services.excel_formula_syntax_v2 import split_formula_args
from app.services.excel_named_ranges_v2 import FormulaNamedRanges


def formula_date_arg(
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
) -> date | None:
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
    return to_formula_date(value)


def formula_holiday_dates_arg(
    arg: str,
    *,
    values_resolver: Any,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> set[date] | None:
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

    holidays: set[date] = set()
    for value in values:
        if value is None or value == "":
            continue
        parsed_date = to_formula_date(value)
        if parsed_date is None:
            return None
        holidays.add(parsed_date)
    return holidays


def formula_weekend_days_arg(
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
) -> set[int] | None:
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
    if isinstance(value, str):
        text = value.strip()
        if re.fullmatch(r"[01]{7}", text):
            weekend_days = {index for index, char in enumerate(text) if char == "1"}
            if len(weekend_days) == 7:
                return None
            return weekend_days
    number = to_formula_number(value)
    if number is None:
        return None
    return weekend_days_from_code(int(number))

def evaluate_date_formula(
    function_name: str,
    args_text: str,
    *,
    scalar_resolver: Any,
    values_resolver: Any,
    today_provider: Any = formula_today,
    now_provider: Any = formula_now,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> date | datetime | int | float | None:
    args = split_formula_args(args_text)
    function_name = function_name.upper()
    def date_arg(arg: str, **_: Any) -> date | None:
        return formula_date_arg(
            arg,
            scalar_resolver=scalar_resolver,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    def holiday_dates_arg(arg: str, **_: Any) -> set[date] | None:
        return formula_holiday_dates_arg(
            arg,
            values_resolver=values_resolver,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    def weekend_days_arg(arg: str, **_: Any) -> set[int] | None:
        return formula_weekend_days_arg(
            arg,
            scalar_resolver=scalar_resolver,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    if function_name == "TODAY":
        return today_provider() if not args else None
    if function_name == "NOW":
        return now_provider() if not args else None

    if function_name == "TIME":
        if len(args) != 3:
            return None
        numbers: list[int] = []
        for arg in args:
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
            number = to_formula_number(value)
            if number is None:
                return None
            number_int = int(number)
            if number_int < 0 or number_int > 32767:
                return None
            numbers.append(number_int)
        hour, minute, second = numbers
        total_seconds = (hour * 3600 + minute * 60 + second) % 86400
        return normalize_formula_number(total_seconds / 86400)

    if function_name == "DATE":
        if len(args) != 3:
            return None
        numbers: list[int] = []
        for arg in args:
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
            number = to_formula_number(value)
            if number is None:
                return None
            numbers.append(int(number))
        year, month, day = numbers
        if year < 1:
            return None
        normalized_year = year + (month - 1) // 12
        normalized_month = (month - 1) % 12 + 1
        try:
            return date(normalized_year, normalized_month, 1) + timedelta(days=day - 1)
        except (OverflowError, ValueError):
            return None

    if function_name in {"HOUR", "MINUTE", "SECOND"}:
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
        parsed_time = time_from_formula_value(value)
        if parsed_time is None:
            return None
        if function_name == "HOUR":
            return parsed_time.hour
        if function_name == "MINUTE":
            return parsed_time.minute
        return parsed_time.second

    if function_name in {"EDATE", "EOMONTH"}:
        if len(args) != 2:
            return None
        start_date = date_arg(
            args[0],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        month_value = scalar_resolver(
            args[1],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        month_number = to_formula_number(month_value)
        if start_date is None or month_number is None:
            return None
        return add_months_to_date(start_date, int(month_number), end_of_month=function_name == "EOMONTH")

    if function_name == "DAYS":
        if len(args) != 2:
            return None
        end_date = date_arg(
            args[0],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        start_date = date_arg(
            args[1],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if end_date is None or start_date is None:
            return None
        return (end_date - start_date).days

    if function_name == "DAYS360":
        if len(args) not in (2, 3):
            return None
        start_date = date_arg(
            args[0],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        end_date = date_arg(
            args[1],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        european_method = False
        if len(args) == 3:
            method_value = scalar_resolver(
                args[2],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
            if isinstance(method_value, bool):
                european_method = method_value
            else:
                method_number = to_formula_number(method_value)
                if method_number is None:
                    return None
                european_method = method_number != 0
        if start_date is None or end_date is None:
            return None
        return formula_days360(start_date, end_date, european_method)

    if function_name == "DATEDIF":
        if len(args) != 3:
            return None
        start_date = date_arg(
            args[0],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        end_date = date_arg(
            args[1],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        unit_value = scalar_resolver(
            args[2],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if start_date is None or end_date is None or not isinstance(unit_value, str):
            return None
        return formula_datedif(start_date, end_date, unit_value)

    if function_name == "YEARFRAC":
        if len(args) not in (2, 3):
            return None
        start_date = date_arg(
            args[0],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        end_date = date_arg(
            args[1],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        basis = 0
        if len(args) == 3:
            basis_value = scalar_resolver(
                args[2],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
            basis_number = to_formula_number(basis_value)
            if basis_number is None or not basis_number.is_integer():
                return None
            basis = int(basis_number)
        if start_date is None or end_date is None:
            return None
        return formula_yearfrac(start_date, end_date, basis)

    if function_name in {"NETWORKDAYS", "WORKDAY", "NETWORKDAYS.INTL", "WORKDAY.INTL"}:
        is_intl_workday = function_name.endswith(".INTL")
        if len(args) < 2 or len(args) > (4 if is_intl_workday else 3):
            return None
        start_date = date_arg(
            args[0],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if start_date is None:
            return None
        holidays: set[date] = set()
        weekend_days = {5, 6}
        holiday_arg_index = 2
        if is_intl_workday:
            holiday_arg_index = 3
            if len(args) >= 3:
                parsed_weekend_days = weekend_days_arg(
                    args[2],
                    evaluated_rows=evaluated_rows,
                    current_row_values=current_row_values,
                    data_rows=data_rows,
                    current_row_number=current_row_number,
                    current_sheet_name=current_sheet_name,
                    workbook_data_rows=workbook_data_rows,
                    named_ranges=named_ranges,
                )
                if parsed_weekend_days is None:
                    return None
                weekend_days = parsed_weekend_days
        if len(args) > holiday_arg_index:
            parsed_holidays = holiday_dates_arg(
                args[holiday_arg_index],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
            if parsed_holidays is None:
                return None
            holidays = parsed_holidays

        if function_name in {"NETWORKDAYS", "NETWORKDAYS.INTL"}:
            end_date = date_arg(
                args[1],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
            if end_date is None:
                return None
            return formula_networkdays(start_date, end_date, holidays, weekend_days)

        days_value = scalar_resolver(
            args[1],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        days_number = to_formula_number(days_value)
        if days_number is None:
            return None
        return formula_workday(start_date, int(days_number), holidays, weekend_days)

    if function_name == "WEEKDAY":
        if len(args) not in (1, 2):
            return None
        parsed_date = date_arg(
            args[0],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if parsed_date is None:
            return None
        return_type = 1
        if len(args) == 2:
            return_type_value = scalar_resolver(
                args[1],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
            return_type_number = to_formula_number(return_type_value)
            if return_type_number is None:
                return None
            return_type = int(return_type_number)
        weekday = parsed_date.weekday()
        if return_type == 1:
            return ((weekday + 1) % 7) + 1
        if return_type == 2:
            return weekday + 1
        if return_type == 3:
            return weekday
        if 11 <= return_type <= 17:
            first_day = return_type - 11
            return ((weekday - first_day) % 7) + 1
        return None

    if function_name in {"WEEKNUM", "ISOWEEKNUM"}:
        if len(args) < 1 or len(args) > (2 if function_name == "WEEKNUM" else 1):
            return None
        parsed_date = date_arg(
            args[0],
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if parsed_date is None:
            return None
        if function_name == "ISOWEEKNUM":
            return parsed_date.isocalendar().week
        return_type = 1
        if len(args) == 2:
            return_type_value = scalar_resolver(
                args[1],
                evaluated_rows=evaluated_rows,
                current_row_values=current_row_values,
                data_rows=data_rows,
                current_row_number=current_row_number,
                current_sheet_name=current_sheet_name,
                workbook_data_rows=workbook_data_rows,
                named_ranges=named_ranges,
            )
            return_type_number = to_formula_number(return_type_value)
            if return_type_number is None or not return_type_number.is_integer():
                return None
            return_type = int(return_type_number)
        return formula_weeknum(parsed_date, return_type)

    if function_name not in {"YEAR", "MONTH", "DAY"} or len(args) != 1:
        return None
    parsed_date = date_arg(
        args[0],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if parsed_date is None:
        return None
    if function_name == "YEAR":
        return parsed_date.year
    if function_name == "MONTH":
        return parsed_date.month
    return parsed_date.day
