from __future__ import annotations

import re
from typing import Any

from app.services.excel_formula_numbers_v2 import to_formula_number


def vlookup_mode_arg(arg: str | None) -> str | None:
    if arg is None:
        return "approximate"
    text = arg.strip().upper()
    if text in {"FALSE", "0"}:
        return "exact"
    if text in {"TRUE", "1"}:
        return "approximate"
    return None


def lookup_equal(left: Any, right: Any) -> bool:
    left_number = to_formula_number(left)
    right_number = to_formula_number(right)
    if left_number is not None and right_number is not None:
        return left_number == right_number
    return str(left).strip().lower() == str(right).strip().lower()


def lookup_compare_key(value: Any) -> tuple[str, float | str] | None:
    number = to_formula_number(value)
    if number is not None:
        return "number", number
    text = str(value).strip().lower()
    return ("text", text) if text else None


def exact_match_index(values: list[Any], lookup_value: Any) -> int | None:
    for index, value in enumerate(values):
        if lookup_equal(lookup_value, value):
            return index
    return None


def search_indices(length: int, search_mode: int = 1) -> range:
    return range(length - 1, -1, -1) if search_mode in {-1, -2} else range(length)


def exact_match_index_with_search(
    values: list[Any], lookup_value: Any, *, search_mode: int = 1,
) -> int | None:
    for index in search_indices(len(values), search_mode):
        if lookup_equal(lookup_value, values[index]):
            return index
    return None


def excel_wildcard_to_regex(pattern: str, *, anchored: bool = True) -> str:
    parts: list[str] = ["^"] if anchored else []
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char == "~" and index + 1 < len(pattern):
            parts.append(re.escape(pattern[index + 1]))
            index += 2
            continue
        parts.append(".*" if char == "*" else "." if char == "?" else re.escape(char))
        index += 1
    if anchored:
        parts.append("$")
    return "".join(parts)


def excel_pattern_uses_wildcard(pattern: str) -> bool:
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char in {"*", "?"}:
            return True
        if char == "~" and index + 1 < len(pattern) and pattern[index + 1] in {"*", "?", "~"}:
            return True
        index += 1
    return False


def wildcard_match_index(values: list[Any], lookup_value: Any, *, search_mode: int = 1) -> int | None:
    pattern = excel_wildcard_to_regex(str(lookup_value).strip())
    for index in search_indices(len(values), search_mode):
        if re.match(pattern, str(values[index]).strip(), re.IGNORECASE):
            return index
    return None


def exact_lookup_matches(lookup_value: Any, candidate: Any, *, allow_wildcard: bool) -> bool:
    if allow_wildcard and isinstance(lookup_value, str) and excel_pattern_uses_wildcard(lookup_value):
        return bool(re.match(excel_wildcard_to_regex(lookup_value.strip()), str(candidate).strip(), re.IGNORECASE))
    return lookup_equal(lookup_value, candidate)


def lookup_compare(left: Any, right: Any) -> int | None:
    left_key = lookup_compare_key(left)
    right_key = lookup_compare_key(right)
    if left_key is None or right_key is None or left_key[0] != right_key[0]:
        return None
    if left_key[1] == right_key[1]:
        return 0
    return -1 if left_key[1] < right_key[1] else 1


def approximate_match_index(values: list[Any], lookup_value: Any, *, ascending: bool = True) -> int | None:
    best_index = None
    for index, value in enumerate(values):
        comparison = lookup_compare(value, lookup_value)
        if comparison is None:
            continue
        if ascending:
            if comparison <= 0:
                best_index = index
            else:
                break
        elif comparison >= 0:
            best_index = index
        else:
            break
    return best_index


def next_larger_match_index(values: list[Any], lookup_value: Any) -> int | None:
    best_index = None
    for index, value in enumerate(values):
        comparison = lookup_compare(value, lookup_value)
        if comparison is None or comparison < 0:
            continue
        if best_index is None:
            best_index = index
            continue
        best_comparison = lookup_compare(value, values[best_index])
        if best_comparison is not None and best_comparison < 0:
            best_index = index
    return best_index
