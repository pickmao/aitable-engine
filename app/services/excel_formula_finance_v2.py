from __future__ import annotations

import math
from datetime import date

from app.services.excel_formula_numbers_v2 import normalize_formula_number


def financial_npv_for_rate(cashflows: list[float], rate: float) -> float | None:
    if rate <= -1:
        return None
    try:
        base = 1 + rate
        total = sum(value / (base ** period) for period, value in enumerate(cashflows))
    except (OverflowError, ZeroDivisionError):
        return None
    return total if math.isfinite(total) else None


def financial_irr(cashflows: list[float], guess: float = 0.1) -> int | float | None:
    if len(cashflows) < 2 or not any(value > 0 for value in cashflows) or not any(value < 0 for value in cashflows):
        return None
    if guess <= -1 or not math.isfinite(guess):
        return None

    rate = guess
    for _ in range(50):
        value = financial_npv_for_rate(cashflows, rate)
        if value is None:
            break
        if abs(value) < 1e-7:
            return normalize_formula_number(rate)
        try:
            base = 1 + rate
            derivative = sum(
                -period * cashflow / (base ** (period + 1))
                for period, cashflow in enumerate(cashflows)
                if period
            )
        except (OverflowError, ZeroDivisionError):
            break
        if derivative == 0 or not math.isfinite(derivative):
            break
        next_rate = rate - value / derivative
        if next_rate <= -0.999999999 or not math.isfinite(next_rate):
            break
        if abs(next_rate - rate) < 1e-10:
            return normalize_formula_number(next_rate)
        rate = next_rate

    sample_rates = [-0.999999, -0.99, -0.95, -0.9, -0.75, -0.5, -0.25, 0, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 50, 100]
    previous_rate: float | None = None
    previous_value: float | None = None
    for candidate_rate in sample_rates:
        candidate_value = financial_npv_for_rate(cashflows, candidate_rate)
        if candidate_value is None:
            continue
        if abs(candidate_value) < 1e-7:
            return normalize_formula_number(candidate_rate)
        if previous_rate is not None and previous_value is not None and previous_value * candidate_value < 0:
            low_rate = previous_rate
            high_rate = candidate_rate
            low_value = previous_value
            for _ in range(100):
                midpoint_rate = (low_rate + high_rate) / 2
                midpoint_value = financial_npv_for_rate(cashflows, midpoint_rate)
                if midpoint_value is None:
                    return None
                if abs(midpoint_value) < 1e-7 or abs(high_rate - low_rate) < 1e-10:
                    return normalize_formula_number(midpoint_rate)
                if low_value * midpoint_value <= 0:
                    high_rate = midpoint_rate
                else:
                    low_rate = midpoint_rate
                    low_value = midpoint_value
        previous_rate = candidate_rate
        previous_value = candidate_value
    return None


def financial_pmt(rate: float, nper: float, pv: float, fv: float = 0.0, type_value: float = 0.0) -> int | float | None:
    if nper == 0 or type_value not in (0.0, 1.0):
        return None
    try:
        if rate == 0:
            return normalize_formula_number(-(pv + fv) / nper)
        factor = (1 + rate) ** nper
        denominator = (1 + rate * type_value) * (factor - 1)
        if denominator == 0:
            return None
        result = -((pv * factor + fv) * rate / denominator)
    except (OverflowError, ZeroDivisionError, ValueError):
        return None
    if not math.isfinite(result):
        return None
    return normalize_formula_number(result)


def financial_period_payment_parts(
    rate: float,
    period: float,
    nper: float,
    pv: float,
    fv: float = 0.0,
    type_value: float = 0.0,
) -> tuple[int | float, int | float] | None:
    if type_value not in (0.0, 1.0):
        return None
    if not period.is_integer() or not nper.is_integer():
        return None
    period_index = int(period)
    period_count = int(nper)
    if period_index < 1 or period_count < 1 or period_index > period_count:
        return None
    payment = financial_pmt(rate, nper, pv, fv, type_value)
    if payment is None:
        return None

    balance = pv
    interest_payment = 0.0
    principal_payment = 0.0
    try:
        for current_period in range(1, period_index + 1):
            if type_value == 1.0 and current_period == 1:
                interest_payment = 0.0
                principal_payment = float(payment)
            else:
                interest_payment = -balance * rate
                principal_payment = float(payment) - interest_payment
            balance += principal_payment
    except (OverflowError, ValueError):
        return None
    if not math.isfinite(interest_payment) or not math.isfinite(principal_payment):
        return None
    return normalize_formula_number(interest_payment), normalize_formula_number(principal_payment)


def financial_cumulative_period_payment_parts(
    rate: float,
    nper: float,
    pv: float,
    start_period: float,
    end_period: float,
    type_value: float = 0.0,
) -> tuple[int | float, int | float] | None:
    if rate <= 0 or pv <= 0 or type_value not in (0.0, 1.0):
        return None
    if not start_period.is_integer() or not end_period.is_integer() or not nper.is_integer():
        return None
    start_index = int(start_period)
    end_index = int(end_period)
    period_count = int(nper)
    if start_index < 1 or end_index < start_index or period_count < 1 or end_index > period_count:
        return None
    if end_index > 10000:
        return None

    total_interest = 0.0
    total_principal = 0.0
    for current_period in range(start_index, end_index + 1):
        payment_parts = financial_period_payment_parts(rate, float(current_period), nper, pv, 0.0, type_value)
        if payment_parts is None:
            return None
        interest_payment, principal_payment = payment_parts
        total_interest += float(interest_payment)
        total_principal += float(principal_payment)
    if not math.isfinite(total_interest) or not math.isfinite(total_principal):
        return None
    return normalize_formula_number(total_interest), normalize_formula_number(total_principal)


def financial_rate_residual(
    rate: float,
    *,
    nper: float,
    pmt: float,
    pv: float,
    fv: float,
    type_value: float,
) -> float | None:
    if rate <= -1:
        return None
    try:
        if abs(rate) < 1e-12:
            result = pv + pmt * nper + fv
        else:
            factor = (1 + rate) ** nper
            result = pv * factor + pmt * (1 + rate * type_value) * (factor - 1) / rate + fv
    except (OverflowError, ZeroDivisionError, ValueError):
        return None
    return result if math.isfinite(result) else None


def financial_rate(
    *,
    nper: float,
    pmt: float,
    pv: float,
    fv: float = 0.0,
    type_value: float = 0.0,
    guess: float = 0.1,
) -> int | float | None:
    if nper == 0 or type_value not in (0.0, 1.0) or guess <= -1 or not math.isfinite(guess):
        return None

    rate = guess
    for _ in range(60):
        value = financial_rate_residual(rate, nper=nper, pmt=pmt, pv=pv, fv=fv, type_value=type_value)
        if value is None:
            break
        if abs(value) < 1e-7:
            return normalize_formula_number(rate)
        step = max(1e-6, abs(rate) * 1e-6)
        left = financial_rate_residual(rate - step, nper=nper, pmt=pmt, pv=pv, fv=fv, type_value=type_value)
        right = financial_rate_residual(rate + step, nper=nper, pmt=pmt, pv=pv, fv=fv, type_value=type_value)
        if left is None or right is None:
            break
        derivative = (right - left) / (2 * step)
        if derivative == 0 or not math.isfinite(derivative):
            break
        next_rate = rate - value / derivative
        if next_rate <= -0.999999999 or not math.isfinite(next_rate):
            break
        if abs(next_rate - rate) < 1e-10:
            return normalize_formula_number(next_rate)
        rate = next_rate

    sample_rates = [-0.999999, -0.99, -0.95, -0.9, -0.75, -0.5, -0.25, 0, 0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 50, 100]
    previous_rate: float | None = None
    previous_value: float | None = None
    for candidate_rate in sample_rates:
        candidate_value = financial_rate_residual(
            candidate_rate,
            nper=nper,
            pmt=pmt,
            pv=pv,
            fv=fv,
            type_value=type_value,
        )
        if candidate_value is None:
            continue
        if abs(candidate_value) < 1e-7:
            return normalize_formula_number(candidate_rate)
        if previous_rate is not None and previous_value is not None and previous_value * candidate_value < 0:
            low_rate = previous_rate
            high_rate = candidate_rate
            low_value = previous_value
            for _ in range(100):
                midpoint_rate = (low_rate + high_rate) / 2
                midpoint_value = financial_rate_residual(
                    midpoint_rate,
                    nper=nper,
                    pmt=pmt,
                    pv=pv,
                    fv=fv,
                    type_value=type_value,
                )
                if midpoint_value is None:
                    return None
                if abs(midpoint_value) < 1e-7 or abs(high_rate - low_rate) < 1e-10:
                    return normalize_formula_number(midpoint_rate)
                if low_value * midpoint_value <= 0:
                    high_rate = midpoint_rate
                else:
                    low_rate = midpoint_rate
                    low_value = midpoint_value
        previous_rate = candidate_rate
        previous_value = candidate_value
    return None



def financial_mirr(cashflows: list[float], finance_rate: float, reinvest_rate: float) -> int | float | None:
    if len(cashflows) < 2 or finance_rate <= -1 or reinvest_rate <= -1:
        return None
    if not any(value > 0 for value in cashflows) or not any(value < 0 for value in cashflows):
        return None
    period_count = len(cashflows)
    try:
        positive_future_value = sum(
            value * ((1 + reinvest_rate) ** (period_count - 1 - period))
            for period, value in enumerate(cashflows)
            if value > 0
        )
        negative_present_value = sum(
            value / ((1 + finance_rate) ** period)
            for period, value in enumerate(cashflows)
            if value < 0
        )
        if positive_future_value <= 0 or negative_present_value >= 0:
            return None
        result = (positive_future_value / -negative_present_value) ** (1 / (period_count - 1)) - 1
    except (OverflowError, ZeroDivisionError):
        return None
    if not math.isfinite(result):
        return None
    return normalize_formula_number(result)


def financial_xnpv_for_rate(cashflows: list[float], dates: list[date], rate: float) -> float | None:
    if len(cashflows) != len(dates) or not cashflows or rate <= -1:
        return None
    start_date = dates[0]
    try:
        base = 1 + rate
        total = 0.0
        for cashflow, cashflow_date in zip(cashflows, dates):
            day_offset = (cashflow_date - start_date).days
            if day_offset < 0:
                return None
            total += cashflow / (base ** (day_offset / 365))
    except (OverflowError, ZeroDivisionError, ValueError):
        return None
    return total if math.isfinite(total) else None


def financial_xirr(cashflows: list[float], dates: list[date], guess: float = 0.1) -> int | float | None:
    if len(cashflows) != len(dates) or len(cashflows) < 2:
        return None
    if not any(value > 0 for value in cashflows) or not any(value < 0 for value in cashflows):
        return None
    if guess <= -1 or not math.isfinite(guess):
        return None
    start_date = dates[0]
    if any((cashflow_date - start_date).days < 0 for cashflow_date in dates):
        return None

    rate = guess
    for _ in range(50):
        value = financial_xnpv_for_rate(cashflows, dates, rate)
        if value is None:
            break
        if abs(value) < 1e-7:
            return normalize_formula_number(rate)
        try:
            base = 1 + rate
            derivative = sum(
                -(cashflow_date - start_date).days
                / 365
                * cashflow
                / (base ** (((cashflow_date - start_date).days / 365) + 1))
                for cashflow, cashflow_date in zip(cashflows, dates)
                if cashflow_date != start_date
            )
        except (OverflowError, ZeroDivisionError, ValueError):
            break
        if derivative == 0 or not math.isfinite(derivative):
            break
        next_rate = rate - value / derivative
        if next_rate <= -0.999999999 or not math.isfinite(next_rate):
            break
        if abs(next_rate - rate) < 1e-10:
            return normalize_formula_number(next_rate)
        rate = next_rate

    sample_rates = [-0.999999, -0.99, -0.95, -0.9, -0.75, -0.5, -0.25, 0, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 50, 100]
    previous_rate: float | None = None
    previous_value: float | None = None
    for candidate_rate in sample_rates:
        candidate_value = financial_xnpv_for_rate(cashflows, dates, candidate_rate)
        if candidate_value is None:
            continue
        if abs(candidate_value) < 1e-7:
            return normalize_formula_number(candidate_rate)
        if previous_rate is not None and previous_value is not None and previous_value * candidate_value < 0:
            low_rate = previous_rate
            high_rate = candidate_rate
            low_value = previous_value
            for _ in range(100):
                midpoint_rate = (low_rate + high_rate) / 2
                midpoint_value = financial_xnpv_for_rate(cashflows, dates, midpoint_rate)
                if midpoint_value is None:
                    return None
                if abs(midpoint_value) < 1e-7 or abs(high_rate - low_rate) < 1e-10:
                    return normalize_formula_number(midpoint_rate)
                if low_value * midpoint_value <= 0:
                    high_rate = midpoint_rate
                else:
                    low_rate = midpoint_rate
                    low_value = midpoint_value
        previous_rate = candidate_rate
        previous_value = candidate_value
    return None
