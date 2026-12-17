from __future__ import annotations

import math
import re
from datetime import date, datetime, time
from fractions import Fraction
from typing import Any

from app.services.excel_formula_dates_v2 import to_formula_date as _to_formula_date
from app.services.excel_formula_datetime_values_v2 import to_formula_datetime as _to_formula_datetime
from app.services.excel_formula_numbers_v2 import (
    round_half_away_from_zero as _round_half_away_from_zero,
    to_formula_number as _to_formula_number,
)


def excel_format_token_matches(format_text: str, token_pattern: re.Pattern[str]) -> list[re.Match[str]]:
    matches: list[re.Match[str]] = []
    index = 0
    while index < len(format_text):
        char = format_text[index]
        if char == '"':
            closing_index = format_text.find('"', index + 1)
            if closing_index == -1:
                index += 1
            else:
                index = closing_index + 1
            continue
        if char == "\\" and index + 1 < len(format_text):
            index += 2
            continue
        match = token_pattern.match(format_text, index)
        if match is not None:
            matches.append(match)
            index = match.end()
            continue
        index += 1
    return matches


def replace_excel_format_tokens(
    format_text: str,
    token_pattern: re.Pattern[str],
    token_value: Any,
) -> str:
    parts: list[str] = []
    index = 0
    while index < len(format_text):
        char = format_text[index]
        if char == '"':
            closing_index = format_text.find('"', index + 1)
            if closing_index == -1:
                parts.append(char)
                index += 1
            else:
                parts.append(format_text[index + 1:closing_index])
                index = closing_index + 1
            continue
        if char == "\\" and index + 1 < len(format_text):
            parts.append(format_text[index + 1])
            index += 2
            continue
        match = token_pattern.match(format_text, index)
        if match is not None:
            parts.append(token_value(match))
            index = match.end()
            continue
        parts.append(char)
        index += 1
    return "".join(parts)


def format_excel_text_date(value: Any, format_text: str) -> str | None:
    normalized_format = format_text.strip().lower()
    if not normalized_format or any(token in normalized_format for token in ("h", "s", "[", "]")):
        return None
    if not any(token in normalized_format for token in ("y", "d")):
        return None

    date_value = _to_formula_date(value)
    if date_value is None:
        return None

    month_names = [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ]

    def token_value(match: re.Match[str]) -> str:
        token = match.group(0).lower()
        if token == "yyyy":
            return f"{date_value.year:04d}"
        if token == "yy":
            return f"{date_value.year % 100:02d}"
        if token == "mmmm":
            return month_names[date_value.month - 1]
        if token == "mmm":
            return month_names[date_value.month - 1][:3]
        if token == "mm":
            return f"{date_value.month:02d}"
        if token == "m":
            return str(date_value.month)
        if token == "dd":
            return f"{date_value.day:02d}"
        if token == "d":
            return str(date_value.day)
        return match.group(0)

    token_pattern = re.compile(r"yyyy|mmmm|mmm|yy|mm|m|dd|d", re.IGNORECASE)
    return replace_excel_format_tokens(format_text, token_pattern, token_value)


def format_excel_text_elapsed_time(value: Any, format_text: str) -> str | None:
    number = _to_formula_number(value)
    if number is None or number < 0:
        return None

    normalized_format = format_text.strip().lower()
    total_seconds = int(round(number * 24 * 60 * 60))

    if normalized_format == "[h]":
        return str(total_seconds // 3600)
    if normalized_format == "[h]:mm":
        hours = total_seconds // 3600
        minutes = (total_seconds % 3600) // 60
        return f"{hours}:{minutes:02d}"
    if normalized_format == "[h]:mm:ss":
        hours = total_seconds // 3600
        minutes = (total_seconds % 3600) // 60
        seconds = total_seconds % 60
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    if normalized_format == "[m]":
        return str(total_seconds // 60)
    if normalized_format == "[m]:ss":
        minutes = total_seconds // 60
        seconds = total_seconds % 60
        return f"{minutes}:{seconds:02d}"
    if normalized_format == "[s]":
        return str(total_seconds)
    return None


def strip_excel_number_format_color_tags(section: str) -> str:
    return re.sub(
        r"\[(?:black|blue|cyan|green|magenta|red|white|yellow|color\d+)\]",
        "",
        section,
        flags=re.IGNORECASE,
    ).strip()


def select_excel_number_format_section(format_text: str, number: float) -> str:
    sections = format_text.split(";")
    if number < 0 and len(sections) >= 2:
        return sections[1].strip()
    if number == 0 and len(sections) >= 3:
        return sections[2].strip()
    return sections[0].strip()


def strip_excel_number_format_condition_tag(section: str, number: float) -> str | None:
    match = re.match(r"^\[(>=|<=|<>|=|>|<)(-?(?:\d+(?:\.\d*)?|\.\d+))\]", section.strip())
    if match is None:
        return section

    operator_text = match.group(1)
    threshold = float(match.group(2))
    if operator_text == ">":
        passed = number > threshold
    elif operator_text == ">=":
        passed = number >= threshold
    elif operator_text == "<":
        passed = number < threshold
    elif operator_text == "<=":
        passed = number <= threshold
    elif operator_text == "=":
        passed = number == threshold
    else:
        passed = number != threshold

    return section[match.end():].strip() if passed else None


def format_excel_text_scientific_number(value: Any, format_text: str) -> str | None:
    number = _to_formula_number(value)
    if number is None:
        return None

    section = select_excel_number_format_section(format_text, number)
    if not section:
        return None
    section = strip_excel_number_format_color_tags(section)
    section = strip_excel_number_format_condition_tag(section, number)
    if section is None:
        return None
    if any(token in section for token in ("[", "]", "?", "/", "@", "%", "$", ",")):
        return None

    section = re.sub(r'".*?"', "", section)
    section = re.sub(r"\\(.)", r"\1", section)
    section = re.sub(r"_[^\s]?", "", section)
    section = re.sub(r"\*[^\s]?", "", section)
    section = section.strip()
    match = re.fullmatch(r"[0#](?:\.([0#]+))?[Ee]\+([0]+)", section)
    if match is None:
        return None

    decimals = len(match.group(1) or "")
    exponent_digits = len(match.group(2))
    mantissa, exponent_text = f"{number:.{decimals}E}".split("E", 1)
    exponent = int(exponent_text)
    exponent_sign = "+" if exponent >= 0 else "-"
    exponent_value = f"{abs(exponent):0{exponent_digits}d}"
    return f"{mantissa}E{exponent_sign}{exponent_value}"


def format_excel_text_fraction_number(value: Any, format_text: str) -> str | None:
    number = _to_formula_number(value)
    if number is None:
        return None

    section = select_excel_number_format_section(format_text, number)
    if not section:
        return None
    section = strip_excel_number_format_color_tags(section)
    section = strip_excel_number_format_condition_tag(section, number)
    if section is None:
        return None
    if any(token in section for token in ("[", "]", "E", "e", "@", "%", "$", ",")):
        return None

    section = re.sub(r'".*?"', "", section)
    section = re.sub(r"\\(.)", r"\1", section)
    section = re.sub(r"_[^\s]?", "", section)
    section = re.sub(r"\*[^\s]?", "", section)
    section = section.strip()

    mixed_match = re.fullmatch(r"([#0?]+)\s+([#0?]+)/([#0?]+)", section)
    improper_match = re.fullmatch(r"([#0?]+)/([#0?]+)", section)
    if mixed_match is None and improper_match is None:
        return None

    numerator_pattern = (mixed_match or improper_match).group(2 if mixed_match else 1)
    denominator_pattern = (mixed_match or improper_match).group(3 if mixed_match else 2)
    if "0" not in numerator_pattern + denominator_pattern and "?" not in numerator_pattern + denominator_pattern:
        return None

    denominator_digits = max(1, len(denominator_pattern))
    max_denominator = (10 ** denominator_digits) - 1
    sign = "-" if number < 0 else ""
    absolute_number = abs(number)

    if mixed_match is not None:
        whole = int(math.floor(absolute_number))
        fraction = Fraction(absolute_number - whole).limit_denominator(max_denominator)
        if fraction.numerator == fraction.denominator:
            whole += 1
            fraction = Fraction(0, 1)
        if fraction.numerator == 0:
            return f"{sign}{whole}"
        whole_prefix = f"{whole} " if whole else ""
        return f"{sign}{whole_prefix}{fraction.numerator}/{fraction.denominator}"

    fraction = Fraction(absolute_number).limit_denominator(max_denominator)
    return f"{sign}{fraction.numerator}/{fraction.denominator}"


def format_excel_text_literal_number_section(value: Any, format_text: str) -> str | None:
    number = _to_formula_number(value)
    if number is None or ";" not in format_text:
        return None

    section = select_excel_number_format_section(format_text, number)
    section = strip_excel_number_format_color_tags(section)
    section = strip_excel_number_format_condition_tag(section, number)
    if section is None:
        return None
    section = re.sub(r'"([^"]*)"', r"\1", section)
    section = re.sub(r"\\(.)", r"\1", section)
    section = re.sub(r"_[^\s]?", "", section)
    section = re.sub(r"\*[^\s]?", "", section).strip()
    if not section:
        return ""
    if re.search(r"[0#?@/\[\]Ee]", section):
        return None
    return section


def extract_excel_number_format_affixes(section: str) -> tuple[str, str, str] | None:
    units: list[dict[str, Any]] = []
    index = 0
    while index < len(section):
        char = section[index]
        if char == '"':
            closing_index = section.find('"', index + 1)
            if closing_index == -1:
                return None
            units.append({
                "text": section[index + 1:closing_index],
                "format": "",
                "literal": True,
            })
            index = closing_index + 1
            continue
        if char == "\\" and index + 1 < len(section):
            units.append({"text": section[index + 1], "format": "", "literal": True})
            index += 2
            continue
        units.append({"text": char, "format": char, "literal": False})
        index += 1

    numeric_unit_indexes = [
        unit_index
        for unit_index, unit in enumerate(units)
        if not unit["literal"] and unit["format"] in "0#.,%$+-()"
    ]
    if not numeric_unit_indexes:
        return None

    first_numeric = min(numeric_unit_indexes)
    last_numeric = max(numeric_unit_indexes)
    prefix = ""
    suffix = ""
    core_parts: list[str] = []
    for unit_index, unit in enumerate(units):
        text = str(unit["text"])
        if unit_index < first_numeric:
            if unit["literal"]:
                prefix += text
            elif text.strip():
                return None
            continue
        if unit_index > last_numeric:
            if unit["literal"] or not text.strip():
                suffix += text
            else:
                return None
            continue
        if unit["literal"]:
            return None
        core_parts.append(str(unit["format"]))

    return "".join(core_parts), prefix, suffix


def format_excel_text_datetime(value: Any, format_text: str) -> str | None:
    normalized_format = format_text.strip().lower()
    if not normalized_format or any(token in normalized_format for token in ("[", "]")):
        return None
    if not any(token in normalized_format for token in ("h", "s")):
        return None

    parsed_value = _to_formula_datetime(value)
    if parsed_value is None:
        return None
    if isinstance(parsed_value, datetime):
        date_value = parsed_value.date()
        time_value = parsed_value.time()
    elif isinstance(parsed_value, date):
        date_value = parsed_value
        time_value = time(0, 0, 0)
    else:
        date_value = None
        time_value = parsed_value

    month_names = [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ]
    token_pattern = re.compile(r"am/pm|a/p|yyyy|mmmm|mmm|yy|hh|h|ss|s|mm|m|dd|d", re.IGNORECASE)
    tokens = excel_format_token_matches(format_text, token_pattern)
    if not tokens:
        return None

    has_date_token = any(token.group(0).lower() in {"yyyy", "yy", "mmmm", "mmm", "dd", "d"} for token in tokens)
    has_ampm = any(token.group(0).lower() in {"am/pm", "a/p"} for token in tokens)

    def is_minute_token(token_index: int) -> bool:
        token = tokens[token_index].group(0).lower()
        if token not in {"m", "mm"}:
            return False
        previous_token = tokens[token_index - 1].group(0).lower() if token_index > 0 else ""
        next_token = tokens[token_index + 1].group(0).lower() if token_index + 1 < len(tokens) else ""
        return (
            previous_token in {"h", "hh"}
            or next_token in {"s", "ss"}
            or not has_date_token
        )

    token_index_by_start = {match.start(): index for index, match in enumerate(tokens)}

    def token_value(match: re.Match[str]) -> str:
        token = match.group(0).lower()
        if token in {"am/pm", "a/p"}:
            if token == "a/p":
                return "A" if time_value.hour < 12 else "P"
            return "AM" if time_value.hour < 12 else "PM"
        if token in {"h", "hh"}:
            hour = time_value.hour
            if has_ampm:
                hour = hour % 12 or 12
            return f"{hour:02d}" if token == "hh" else str(hour)
        if token in {"s", "ss"}:
            return f"{time_value.second:02d}" if token == "ss" else str(time_value.second)
        if token in {"m", "mm"} and is_minute_token(token_index_by_start[match.start()]):
            return f"{time_value.minute:02d}" if token == "mm" else str(time_value.minute)
        if date_value is None:
            return match.group(0)
        if token == "yyyy":
            return f"{date_value.year:04d}"
        if token == "yy":
            return f"{date_value.year % 100:02d}"
        if token == "mmmm":
            return month_names[date_value.month - 1]
        if token == "mmm":
            return month_names[date_value.month - 1][:3]
        if token == "mm":
            return f"{date_value.month:02d}"
        if token == "m":
            return str(date_value.month)
        if token == "dd":
            return f"{date_value.day:02d}"
        if token == "d":
            return str(date_value.day)
        return match.group(0)

    return replace_excel_format_tokens(format_text, token_pattern, token_value)


def format_excel_text_number(value: Any, format_text: str) -> str | None:
    number = _to_formula_number(value)
    if number is None:
        return None

    section = select_excel_number_format_section(format_text, number)
    if not section:
        return None
    section = strip_excel_number_format_color_tags(section)
    section = strip_excel_number_format_condition_tag(section, number)
    if section is None:
        return None

    affix_result = extract_excel_number_format_affixes(section)
    if affix_result is None:
        return None
    section, prefix_literal, suffix_literal = affix_result
    if any(token in section for token in ("[", "]", "?", "/", "E", "e", "@")):
        return None
    section = re.sub(r"\\(.)", r"\1", section)
    section = re.sub(r"_[^\s]?", "", section)
    section = re.sub(r"\*[^\s]?", "", section)
    section = section.strip()
    if not section:
        return None
    if re.search(r"[^0#.,%$+\-() ]", section):
        return None

    is_percent = "%" in section
    currency_prefix = "$" if "$" in section else ""
    explicit_positive_plus = section.startswith("+")
    numeric_pattern = section.replace("%", "").replace("$", "").replace("+", "").replace("-", "").strip()
    negative_parentheses = numeric_pattern.startswith("(") and numeric_pattern.endswith(")")
    numeric_pattern = numeric_pattern.strip("()").strip()
    if not numeric_pattern or not re.search(r"[0#]", numeric_pattern):
        return None

    scaled = number * 100 if is_percent else number
    decimals = 0
    if "." in numeric_pattern:
        decimals = sum(1 for char in numeric_pattern.split(".", 1)[1] if char in "0#")
    integer_pattern = numeric_pattern.split(".", 1)[0]
    use_grouping = "," in integer_pattern
    min_integer_digits = integer_pattern.replace(",", "").count("0")

    abs_scaled = abs(scaled)
    formatted = f"{abs_scaled:,.{decimals}f}" if use_grouping else f"{abs_scaled:.{decimals}f}"
    if min_integer_digits and not use_grouping:
        integer_part, _, decimal_part = formatted.partition(".")
        integer_part = integer_part.zfill(min_integer_digits)
        formatted = integer_part + (f".{decimal_part}" if decimal_part else "")

    formatted = f"{currency_prefix}{formatted}{'%' if is_percent else ''}"
    if scaled < 0:
        formatted = f"({formatted})" if negative_parentheses else f"-{formatted}"
    elif explicit_positive_plus:
        formatted = f"+{formatted}"
    return f"{prefix_literal}{formatted}{suffix_literal}"


def format_excel_text_value(value: Any, format_text: str) -> str | None:
    if not format_text.strip():
        return None
    elapsed_time_result = format_excel_text_elapsed_time(value, format_text)
    if elapsed_time_result is not None:
        return elapsed_time_result
    scientific_number_result = format_excel_text_scientific_number(value, format_text)
    if scientific_number_result is not None:
        return scientific_number_result
    fraction_number_result = format_excel_text_fraction_number(value, format_text)
    if fraction_number_result is not None:
        return fraction_number_result
    literal_number_section_result = format_excel_text_literal_number_section(value, format_text)
    if literal_number_section_result is not None:
        return literal_number_section_result
    number_result = format_excel_text_number(value, format_text)
    if number_result is not None:
        return number_result
    datetime_result = format_excel_text_datetime(value, format_text)
    if datetime_result is not None:
        return datetime_result
    date_result = format_excel_text_date(value, format_text)
    if date_result is not None:
        return date_result
    return None


def format_excel_fixed_value(
    value: Any,
    *,
    decimals: int,
    use_commas: bool,
    currency: bool = False,
) -> str | None:
    number = _to_formula_number(value)
    if number is None:
        return None
    if abs(decimals) > 15:
        return None

    rounded = _round_half_away_from_zero(float(number), decimals)
    display_decimals = max(decimals, 0)
    formatted = (
        f"{abs(rounded):,.{display_decimals}f}"
        if use_commas
        else f"{abs(rounded):.{display_decimals}f}"
    )
    if currency:
        formatted = f"${formatted}"
        return f"({formatted})" if rounded < 0 else formatted
    return f"-{formatted}" if rounded < 0 else formatted
