from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from typing import Any

from openpyxl.utils.datetime import from_excel

from app.services.excel_formula_numbers_v2 import normalize_formula_number


def to_formula_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            converted = from_excel(value)
        except (OverflowError, ValueError, TypeError):
            return None
        if isinstance(converted, datetime):
            return converted.date()
        return converted if isinstance(converted, date) else None
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y"):
            try:
                return datetime.strptime(stripped, fmt).date()
            except ValueError:
                continue
        try:
            return datetime.fromisoformat(stripped).date()
        except ValueError:
            return None
    return None


def last_day_of_month(year: int, month: int) -> date | None:
    try:
        if month == 12:
            return date(year + 1, 1, 1) - timedelta(days=1)
        return date(year, month + 1, 1) - timedelta(days=1)
    except (OverflowError, ValueError):
        return None


def add_months_to_date(value: date, months: int, *, end_of_month: bool = False) -> date | None:
    target_month_index = value.year * 12 + value.month - 1 + months
    if target_month_index < 0:
        return None
    target_year = target_month_index // 12
    target_month = target_month_index % 12 + 1
    last_day = last_day_of_month(target_year, target_month)
    if last_day is None:
        return None
    if end_of_month:
        return last_day
    try:
        return date(target_year, target_month, min(value.day, last_day.day))
    except ValueError:
        return None


def formula_today() -> date:
    return date.today()


def formula_now() -> datetime:
    return datetime.now().replace(microsecond=0)


def weekend_days_from_code(code: int) -> set[int] | None:
    two_day_weekends = {
        1: {5, 6}, 2: {6, 0}, 3: {0, 1}, 4: {1, 2},
        5: {2, 3}, 6: {3, 4}, 7: {4, 5},
    }
    if code in two_day_weekends:
        return two_day_weekends[code]
    if 11 <= code <= 17:
        return {(code - 12) % 7}
    return None


def is_formula_workday(value: date, holidays: set[date], weekend_days: set[int]) -> bool:
    return value.weekday() not in weekend_days and value not in holidays


def formula_networkdays(start_date: date, end_date: date, holidays: set[date], weekend_days: set[int]) -> int:
    sign = 1
    if start_date > end_date:
        start_date, end_date = end_date, start_date
        sign = -1
    count = 0
    current = start_date
    while current <= end_date:
        if is_formula_workday(current, holidays, weekend_days):
            count += 1
        current += timedelta(days=1)
    return sign * count


def formula_workday(start_date: date, days: int, holidays: set[date], weekend_days: set[int]) -> date:
    if days == 0:
        return start_date
    current = start_date
    step = 1 if days > 0 else -1
    remaining = abs(days)
    while remaining:
        current += timedelta(days=step)
        if is_formula_workday(current, holidays, weekend_days):
            remaining -= 1
    return current


def _clamped_month_day(year: int, month: int, day: int) -> date | None:
    last_day = last_day_of_month(year, month)
    if last_day is None:
        return None
    try:
        return date(year, month, min(day, last_day.day))
    except ValueError:
        return None


def formula_datedif(start_date: date, end_date: date, unit: str) -> int | None:
    if end_date < start_date:
        return None
    normalized_unit = unit.upper()
    if normalized_unit == "D":
        return (end_date - start_date).days
    month_diff = (end_date.year - start_date.year) * 12 + end_date.month - start_date.month
    if end_date.day < start_date.day:
        month_diff -= 1
    if normalized_unit == "M":
        return month_diff
    if normalized_unit == "Y":
        return month_diff // 12
    if normalized_unit == "YM":
        return month_diff % 12
    if normalized_unit == "MD":
        anchor = add_months_to_date(start_date, month_diff)
        return None if anchor is None else (end_date - anchor).days
    if normalized_unit == "YD":
        anchor = _clamped_month_day(end_date.year, start_date.month, start_date.day)
        if anchor is None:
            return None
        if anchor > end_date:
            anchor = _clamped_month_day(end_date.year - 1, start_date.month, start_date.day)
        return None if anchor is None else (end_date - anchor).days
    return None


def _is_last_day_of_february(value: date) -> bool:
    return value.month == 2 and value == last_day_of_month(value.year, 2)


def _yearfrac_30_360_us(start_date: date, end_date: date) -> float:
    start_day, end_day = start_date.day, end_date.day
    if start_day == 31 or _is_last_day_of_february(start_date):
        start_day = 30
    if end_day == 31 and start_day >= 30:
        end_day = 30
    if _is_last_day_of_february(end_date) and start_day >= 30:
        end_day = 30
    return ((end_date.year - start_date.year) * 360 + (end_date.month - start_date.month) * 30 + end_day - start_day) / 360


def _yearfrac_30_360_european(start_date: date, end_date: date) -> float:
    return ((end_date.year - start_date.year) * 360 + (end_date.month - start_date.month) * 30 + min(end_date.day, 30) - min(start_date.day, 30)) / 360


def _days360_us(start_date: date, end_date: date) -> int:
    start_day, end_day = start_date.day, end_date.day
    if start_day == 31 or _is_last_day_of_february(start_date):
        start_day = 30
    if end_day == 31 and start_day >= 30:
        end_day = 30
    if _is_last_day_of_february(end_date) and start_day >= 30:
        end_day = 30
    return (end_date.year - start_date.year) * 360 + (end_date.month - start_date.month) * 30 + end_day - start_day


def _days360_european(start_date: date, end_date: date) -> int:
    return (end_date.year - start_date.year) * 360 + (end_date.month - start_date.month) * 30 + min(end_date.day, 30) - min(start_date.day, 30)


def _yearfrac_actual_actual(start_date: date, end_date: date) -> float:
    total = 0.0
    current = start_date
    while current < end_date:
        next_year = date(current.year + 1, 1, 1)
        segment_end = min(end_date, next_year)
        total += (segment_end - current).days / (366 if calendar.isleap(current.year) else 365)
        current = segment_end
    return total


def formula_yearfrac(start_date: date, end_date: date, basis: int = 0) -> int | float | None:
    if end_date < start_date or basis not in {0, 1, 2, 3, 4}:
        return None
    actual_days = (end_date - start_date).days
    calculations = {
        0: lambda: _yearfrac_30_360_us(start_date, end_date),
        1: lambda: _yearfrac_actual_actual(start_date, end_date),
        2: lambda: actual_days / 360,
        3: lambda: actual_days / 365,
        4: lambda: _yearfrac_30_360_european(start_date, end_date),
    }
    return normalize_formula_number(calculations[basis]())


def formula_days360(start_date: date, end_date: date, european_method: bool = False) -> int | None:
    if end_date < start_date:
        return None
    return _days360_european(start_date, end_date) if european_method else _days360_us(start_date, end_date)


def formula_weeknum(value: date, return_type: int = 1) -> int | None:
    if return_type == 21:
        return value.isocalendar().week
    first_day = {1: 6, 2: 0, 11: 0, 12: 1, 13: 2, 14: 3, 15: 4, 16: 5, 17: 6}.get(return_type)
    if first_day is None:
        return None
    year_start = date(value.year, 1, 1)
    offset = (year_start.weekday() - first_day) % 7
    return ((value - year_start).days + offset) // 7 + 1
