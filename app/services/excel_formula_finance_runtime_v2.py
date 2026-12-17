from __future__ import annotations

import math
from datetime import date
from typing import Any

from app.services.excel_formula_dates_v2 import to_formula_date
from app.services.excel_formula_finance_v2 import (
    financial_cumulative_period_payment_parts,
    financial_irr,
    financial_mirr,
    financial_period_payment_parts,
    financial_pmt,
    financial_rate,
    financial_xirr,
    financial_xnpv_for_rate,
)
from app.services.excel_formula_numbers_v2 import normalize_formula_number, to_formula_number
from app.services.excel_formula_syntax_v2 import split_formula_args
from app.services.excel_named_ranges_v2 import FormulaNamedRanges


def evaluate_financial_formula(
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
    normalized_function_name = function_name.upper()
    args = split_formula_args(args_text)

    def scalar_number(arg: str) -> float | None:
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
        return to_formula_number(value)

    def value_numbers(arg: str) -> list[float] | None:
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
        numbers = [number for value in values if (number := to_formula_number(value)) is not None]
        return numbers or None

    def value_dates(arg: str) -> list[date] | None:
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
        dates = [to_formula_date(value) for value in values]
        if any(parsed_date is None for parsed_date in dates):
            return None
        return [parsed_date for parsed_date in dates if parsed_date is not None]

    if normalized_function_name == "IRR":
        if len(args) not in (1, 2):
            return None
        cashflows = value_numbers(args[0])
        if cashflows is None:
            return None
        guess = 0.1
        if len(args) == 2:
            guess_value = scalar_number(args[1])
            if guess_value is None:
                return None
            guess = guess_value
        return financial_irr(cashflows, guess)

    if normalized_function_name == "MIRR":
        if len(args) != 3:
            return None
        cashflows = value_numbers(args[0])
        finance_rate = scalar_number(args[1])
        reinvest_rate = scalar_number(args[2])
        if cashflows is None or finance_rate is None or reinvest_rate is None:
            return None
        return financial_mirr(cashflows, finance_rate, reinvest_rate)

    if normalized_function_name == "XIRR":
        if len(args) not in (2, 3):
            return None
        cashflows = value_numbers(args[0])
        dates = value_dates(args[1])
        if cashflows is None or dates is None:
            return None
        guess = 0.1
        if len(args) == 3:
            guess_value = scalar_number(args[2])
            if guess_value is None:
                return None
            guess = guess_value
        return financial_xirr(cashflows, dates, guess)

    if normalized_function_name == "NPV":
        if len(args) < 2:
            return None
        rate = scalar_number(args[0])
        if rate is None or rate == -1:
            return None

        cashflows: list[float] = []
        for arg in args[1:]:
            numbers = value_numbers(arg)
            if numbers is None:
                return None
            cashflows.extend(numbers)
        if not cashflows:
            return None
        try:
            return normalize_formula_number(
                sum(value / ((1 + rate) ** period) for period, value in enumerate(cashflows, start=1))
            )
        except (OverflowError, ZeroDivisionError):
            return None

    if normalized_function_name == "XNPV":
        if len(args) != 3:
            return None
        rate = scalar_number(args[0])
        cashflows = value_numbers(args[1])
        dates = value_dates(args[2])
        if rate is None or cashflows is None or dates is None:
            return None
        result = financial_xnpv_for_rate(cashflows, dates, rate)
        return None if result is None else normalize_formula_number(result)

    if normalized_function_name in {"EFFECT", "NOMINAL"}:
        if len(args) != 2:
            return None
        numbers = [scalar_number(arg) for arg in args]
        if any(number is None for number in numbers):
            return None
        rate = numbers[0]
        periods_per_year = numbers[1]
        assert rate is not None
        assert periods_per_year is not None
        period_count = int(periods_per_year)
        if rate <= 0 or period_count < 1:
            return None
        try:
            if normalized_function_name == "EFFECT":
                result = (1 + rate / period_count) ** period_count - 1
            else:
                result = period_count * ((1 + rate) ** (1 / period_count) - 1)
        except (OverflowError, ZeroDivisionError, ValueError):
            return None
        if not math.isfinite(result):
            return None
        return normalize_formula_number(result)

    if normalized_function_name in {"SLN", "SYD", "DDB", "DB"}:
        min_args = 3 if normalized_function_name == "SLN" else 4
        max_args = 5 if normalized_function_name in {"DDB", "DB"} else min_args
        if len(args) < min_args or len(args) > max_args:
            return None
        numbers = [scalar_number(arg) for arg in args]
        if any(number is None for number in numbers):
            return None
        cost = numbers[0]
        salvage = numbers[1]
        life = numbers[2]
        assert cost is not None
        assert salvage is not None
        assert life is not None
        if life <= 0:
            return None
        try:
            if normalized_function_name == "SLN":
                result = (cost - salvage) / life
            elif normalized_function_name == "SYD":
                period = numbers[3]
                assert period is not None
                if period < 1 or period > life:
                    return None
                result = (cost - salvage) * (life - period + 1) * 2 / (life * (life + 1))
            elif normalized_function_name == "DDB":
                period = numbers[3]
                factor = numbers[4] if len(numbers) == 5 else 2.0
                assert period is not None
                assert factor is not None
                if period < 1 or period > life or factor <= 0:
                    return None
                book_value = cost
                result = 0.0
                for current_period in range(1, int(period) + 1):
                    result = min(book_value * factor / life, book_value - salvage)
                    book_value -= result
                    if current_period == int(period):
                        break
            else:
                period = numbers[3]
                month = numbers[4] if len(numbers) == 5 else 12.0
                assert period is not None
                assert month is not None
                if not life.is_integer() or not period.is_integer() or not month.is_integer():
                    return None
                period_index = int(period)
                life_periods = int(life)
                month_count = int(month)
                max_period = life_periods + (1 if month_count < 12 else 0)
                if (
                    cost <= 0
                    or salvage < 0
                    or salvage >= cost
                    or life_periods < 1
                    or period_index < 1
                    or period_index > max_period
                    or month_count < 1
                    or month_count > 12
                ):
                    return None
                rate = round(1 - (salvage / cost) ** (1 / life_periods), 3)
                accumulated_depreciation = 0.0
                result = 0.0
                for current_period in range(1, period_index + 1):
                    if current_period == 1:
                        result = cost * rate * month_count / 12
                    elif current_period == life_periods + 1:
                        result = (cost - accumulated_depreciation) * rate * (12 - month_count) / 12
                    else:
                        result = (cost - accumulated_depreciation) * rate
                    accumulated_depreciation += result
        except (OverflowError, ZeroDivisionError, ValueError):
            return None
        if not math.isfinite(result):
            return None
        return normalize_formula_number(result)

    if normalized_function_name == "RATE":
        if len(args) < 3 or len(args) > 6:
            return None
        numbers = [scalar_number(arg) for arg in args]
        if any(number is None for number in numbers):
            return None
        nper = numbers[0]
        pmt = numbers[1]
        pv = numbers[2]
        fv = numbers[3] if len(numbers) >= 4 else 0.0
        type_value = numbers[4] if len(numbers) >= 5 else 0.0
        guess = numbers[5] if len(numbers) >= 6 else 0.1
        assert nper is not None
        assert pmt is not None
        assert pv is not None
        assert fv is not None
        assert type_value is not None
        assert guess is not None
        return financial_rate(nper=nper, pmt=pmt, pv=pv, fv=fv, type_value=type_value, guess=guess)

    if normalized_function_name in {"IPMT", "PPMT"}:
        if len(args) < 4 or len(args) > 6:
            return None
        numbers = [scalar_number(arg) for arg in args]
        if any(number is None for number in numbers):
            return None
        rate = numbers[0]
        period = numbers[1]
        nper = numbers[2]
        pv = numbers[3]
        fv = numbers[4] if len(numbers) >= 5 else 0.0
        type_value = numbers[5] if len(numbers) >= 6 else 0.0
        assert rate is not None
        assert period is not None
        assert nper is not None
        assert pv is not None
        assert fv is not None
        assert type_value is not None
        payment_parts = financial_period_payment_parts(rate, period, nper, pv, fv, type_value)
        if payment_parts is None:
            return None
        interest_payment, principal_payment = payment_parts
        return interest_payment if normalized_function_name == "IPMT" else principal_payment

    if normalized_function_name in {"CUMIPMT", "CUMPRINC"}:
        if len(args) != 6:
            return None
        numbers = [scalar_number(arg) for arg in args]
        if any(number is None for number in numbers):
            return None
        rate = numbers[0]
        nper = numbers[1]
        pv = numbers[2]
        start_period = numbers[3]
        end_period = numbers[4]
        type_value = numbers[5]
        assert rate is not None
        assert nper is not None
        assert pv is not None
        assert start_period is not None
        assert end_period is not None
        assert type_value is not None
        payment_parts = financial_cumulative_period_payment_parts(
            rate,
            nper,
            pv,
            start_period,
            end_period,
            type_value,
        )
        if payment_parts is None:
            return None
        interest_payment, principal_payment = payment_parts
        return interest_payment if normalized_function_name == "CUMIPMT" else principal_payment

    if normalized_function_name == "NPER":
        if len(args) < 3 or len(args) > 5:
            return None
        numbers = [scalar_number(arg) for arg in args]
        if any(number is None for number in numbers):
            return None
        rate = numbers[0]
        pmt = numbers[1]
        pv = numbers[2]
        fv = numbers[3] if len(numbers) >= 4 else 0.0
        type_value = numbers[4] if len(numbers) >= 5 else 0.0
        assert rate is not None
        assert pmt is not None
        assert pv is not None
        assert fv is not None
        assert type_value is not None
        if type_value not in (0.0, 1.0):
            return None
        try:
            if rate == 0:
                if pmt == 0:
                    return None
                return normalize_formula_number(-(pv + fv) / pmt)
            if rate <= -1:
                return None
            adjusted_payment = pmt * (1 + rate * type_value)
            denominator = pv * rate + adjusted_payment
            numerator = adjusted_payment - fv * rate
            if denominator == 0:
                return None
            ratio = numerator / denominator
            if ratio <= 0 or 1 + rate <= 0:
                return None
            return normalize_formula_number(math.log(ratio) / math.log(1 + rate))
        except (OverflowError, ZeroDivisionError, ValueError):
            return None

    if normalized_function_name not in {"PMT", "PV", "FV"}:
        return None
    min_args = 3
    max_args = 5
    if len(args) < min_args or len(args) > max_args:
        return None

    numbers = [scalar_number(arg) for arg in args]
    if any(number is None for number in numbers):
        return None
    rate = numbers[0]
    nper = numbers[1]
    assert rate is not None
    assert nper is not None
    if nper == 0:
        return None

    type_value = numbers[4] if len(numbers) >= 5 else 0.0
    assert type_value is not None
    if type_value not in (0.0, 1.0):
        return None

    try:
        if normalized_function_name == "PMT":
            pv = numbers[2]
            fv = numbers[3] if len(numbers) >= 4 else 0.0
            assert pv is not None
            assert fv is not None
            return financial_pmt(rate, nper, pv, fv, type_value)

        if normalized_function_name == "PV":
            pmt = numbers[2]
            fv = numbers[3] if len(numbers) >= 4 else 0.0
            assert pmt is not None
            assert fv is not None
            if rate == 0:
                return normalize_formula_number(-(fv + pmt * nper))
            factor = (1 + rate) ** nper
            annuity_factor = ((factor - 1) / rate) * (1 + rate * type_value)
            if factor == 0:
                return None
            return normalize_formula_number(-(fv + pmt * annuity_factor) / factor)

        pmt = numbers[2]
        pv = numbers[3] if len(numbers) >= 4 else 0.0
        assert pmt is not None
        assert pv is not None
        if rate == 0:
            return normalize_formula_number(-(pv + pmt * nper))
        factor = (1 + rate) ** nper
        annuity_factor = ((factor - 1) / rate) * (1 + rate * type_value)
        return normalize_formula_number(-(pv * factor + pmt * annuity_factor))
    except (OverflowError, ZeroDivisionError, TypeError):
        return None
