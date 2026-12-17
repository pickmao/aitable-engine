from __future__ import annotations

import re


CELL_REF_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_])\$?([A-Z]{1,3})\$?(\d+)(?![A-Za-z0-9_])(?!(?:\s*)\()"
)
SHEET_CELL_REF_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_])(?:'((?:[^']|'')+)'|([A-Za-z_][A-Za-z0-9_ .-]*))!\$?([A-Z]{1,3})\$?(\d+)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)


def split_formula_args(text: str, *, keep_empty: bool = False) -> list[str]:
    """Split comma-separated Excel formula arguments outside strings/nesting."""

    args: list[str] = []
    start = 0
    depth = 0
    in_string = False
    index = 0
    while index < len(text):
        char = text[index]
        if char == '"':
            if in_string and index + 1 < len(text) and text[index + 1] == '"':
                index += 2
                continue
            in_string = not in_string
        elif not in_string:
            if char == "(":
                depth += 1
            elif char == ")" and depth:
                depth -= 1
            elif char == "," and depth == 0:
                arg = text[start:index].strip()
                if arg or keep_empty:
                    args.append(arg)
                start = index + 1
        index += 1
    arg = text[start:].strip()
    if arg or keep_empty:
        args.append(arg)
    return args
