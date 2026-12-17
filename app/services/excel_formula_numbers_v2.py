from __future__ import annotations

import math
import re
from datetime import datetime
from typing import Any

from openpyxl.utils.datetime import to_excel


def to_formula_number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            return None
    return None


def normalize_formula_number(value: float) -> int | float:
    return int(value) if float(value).is_integer() else value


def round_half_away_from_zero(value: float, precision: int) -> float:
    factor = 10 ** precision
    scaled = value * factor
    rounded = math.floor(abs(scaled) + 0.5)
    return (rounded if scaled >= 0 else -rounded) / factor


def to_formula_a_number(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return 0.0
        try:
            return float(text)
        except ValueError:
            return 0.0
    return None


def parse_excel_value_number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None

    is_negative = False
    if text.startswith("(") and text.endswith(")"):
        is_negative = True
        text = text[1:-1].strip()

    is_percent = False
    if text.endswith("%"):
        is_percent = True
        text = text[:-1].strip()
    if text.endswith("-"):
        is_negative = True
        text = text[:-1].strip()

    text = text.strip(" \t\r\n$\u20ac\u00a3\u00a5\uffe5").replace(",", "")
    if not text:
        return None

    fraction_match = re.match(r"^([+-])?(?:(\d+)\s+)?(\d+)\s*/\s*(\d+)$", text)
    if fraction_match:
        sign_text, whole_text, numerator_text, denominator_text = fraction_match.groups()
        denominator = int(denominator_text)
        if denominator == 0:
            return None
        parsed = (int(whole_text) if whole_text else 0) + int(numerator_text) / denominator
        if sign_text == "-" or is_negative:
            parsed = -abs(parsed)
        if is_percent:
            parsed /= 100
        return parsed

    if not re.match(r"^[+-]?(?:\d+|\d*\.\d+)(?:[eE][+-]?\d+)?$", text):
        return None
    try:
        parsed = float(text)
    except ValueError:
        return None
    if is_negative:
        parsed = -abs(parsed)
    if is_percent:
        parsed /= 100
    return parsed


def parse_excel_numbervalue_number(
    value: Any,
    *,
    decimal_separator: str = ".",
    group_separator: str = ",",
) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if len(decimal_separator) != 1:
        return None
    if group_separator and len(group_separator) != 1:
        return None
    if group_separator and decimal_separator == group_separator:
        return None

    text = str(value).strip()
    if not text:
        return None

    is_negative = False
    if text.startswith("(") and text.endswith(")"):
        is_negative = True
        text = text[1:-1].strip()
    if text.endswith("-"):
        is_negative = True
        text = text[:-1].strip()

    percent_count = 0
    while text.endswith("%"):
        percent_count += 1
        text = text[:-1].strip()

    text = text.strip(" \t\r\n$\u20ac\u00a3\u00a5\uffe5")
    if not text:
        return None
    if group_separator:
        text = text.replace(group_separator, "")
    if decimal_separator != ".":
        text = text.replace(decimal_separator, ".")
    if text.count(".") > 1:
        return None
    if not re.match(r"^[+-]?(?:\d+|\d*\.\d+)(?:[eE][+-]?\d+)?$", text):
        return None

    try:
        parsed = float(text)
    except ValueError:
        return None
    if is_negative:
        parsed = -abs(parsed)
    if percent_count:
        parsed /= 100 ** percent_count
    return parsed


def parse_excel_value_date_number(value: Any) -> float | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None

    time_match = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$", text)
    if time_match is not None:
        hour_text, minute_text, second_text = time_match.groups()
        hour = int(hour_text)
        minute = int(minute_text)
        second = int(second_text or 0)
        if hour > 23 or minute > 59 or second > 59:
            return None
        return (hour * 3600 + minute * 60 + second) / 86400

    normalized = text.replace("T", " ")
    year_first_datetime = re.match(
        r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?$",
        normalized,
    )
    if not year_first_datetime:
        return None

    year_text, month_text, day_text, hour_text, minute_text, second_text = year_first_datetime.groups()
    try:
        parsed = datetime(
            int(year_text),
            int(month_text),
            int(day_text),
            int(hour_text or 0),
            int(minute_text or 0),
            int(second_text or 0),
        )
    except ValueError:
        return None
    if hour_text is None:
        return float(to_excel(parsed.date()))
    return float(to_excel(parsed))


def round_away_from_zero(value: float, precision: int) -> float:
    factor = 10 ** precision
    scaled = value * factor
    rounded = math.ceil(abs(scaled)) if scaled >= 0 else -math.ceil(abs(scaled))
    return rounded / factor


def round_toward_zero(value: float, precision: int) -> float:
    factor = 10 ** precision
    scaled = value * factor
    rounded = math.floor(abs(scaled)) if scaled >= 0 else -math.floor(abs(scaled))
    return rounded / factor


def formula_nonnegative_int(value: Any, function_name: str) -> int:
    number = float(value)
    if number < 0:
        raise ValueError(f"{function_name} requires non-negative arguments")
    return int(number)


def ceiling_math(value: float, significance: float, mode: float) -> float:
    if significance == 0:
        raise ValueError("CEILING.MATH requires non-zero significance")
    step = abs(significance)
    quotient = abs(value) / step
    if value >= 0:
        return math.ceil(quotient) * step
    rounded = math.ceil(quotient) if mode else math.floor(quotient)
    return -rounded * step


def floor_math(value: float, significance: float, mode: float) -> float:
    if significance == 0:
        raise ValueError("FLOOR.MATH requires non-zero significance")
    step = abs(significance)
    quotient = abs(value) / step
    if value >= 0:
        return math.floor(quotient) * step
    rounded = math.floor(quotient) if mode else math.ceil(quotient)
    return -rounded * step
