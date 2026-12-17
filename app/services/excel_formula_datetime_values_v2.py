from __future__ import annotations

import re
from datetime import date, datetime, time
from typing import Any

from openpyxl.utils.datetime import from_excel

from app.services.excel_formula_dates_v2 import to_formula_date


def to_formula_datetime(value: Any) -> datetime | date | time | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, (date, time)):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            converted = from_excel(value)
        except (OverflowError, ValueError, TypeError):
            return None
        return converted if isinstance(converted, (datetime, date, time)) else None
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        try:
            return datetime.fromisoformat(stripped)
        except ValueError:
            pass
        for fmt in ("%H:%M:%S", "%H:%M"):
            try:
                return datetime.strptime(stripped, fmt).time()
            except ValueError:
                continue
        return to_formula_date(stripped)
    return None


def time_fraction(value: time) -> float:
    total_seconds = value.hour * 3600 + value.minute * 60 + value.second + value.microsecond / 1_000_000
    return total_seconds / 86400


def parse_excel_timevalue_number(value: Any) -> float | None:
    if isinstance(value, datetime):
        return time_fraction(value.time())
    if isinstance(value, time):
        return time_fraction(value)
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    datetime_text = text.replace("T", " ")
    if re.search(r"\d{1,2}:\d{2}", datetime_text):
        try:
            return time_fraction(datetime.fromisoformat(datetime_text).time())
        except ValueError:
            pass
    time_match = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$", text)
    if time_match is None:
        return None
    hour_text, minute_text, second_text = time_match.groups()
    hour, minute, second = int(hour_text), int(minute_text), int(second_text or 0)
    if hour > 23 or minute > 59 or second > 59:
        return None
    return (hour * 3600 + minute * 60 + second) / 86400


def time_from_formula_value(value: Any) -> time | None:
    if isinstance(value, datetime):
        return value.time()
    if isinstance(value, time):
        return value
    if isinstance(value, date):
        return time(0, 0, 0)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value < 0:
            return None
        total_seconds = int(round((value % 1) * 86400)) % 86400
        return time(total_seconds // 3600, (total_seconds % 3600) // 60, total_seconds % 60)
    parsed_datetime = to_formula_datetime(value)
    if isinstance(parsed_datetime, datetime):
        return parsed_datetime.time()
    if isinstance(parsed_datetime, time):
        return parsed_datetime
    if isinstance(parsed_datetime, date):
        return time(0, 0, 0)
    return None
