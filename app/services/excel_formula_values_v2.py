from __future__ import annotations

from datetime import date, datetime
from typing import Any

from openpyxl.utils.datetime import to_excel

from app.services.excel_formula_numbers_v2 import normalize_formula_number


def formula_text_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(normalize_formula_number(float(value)))
    return str(value)


def formula_n_value(value: Any) -> int | float:
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, datetime):
        return normalize_formula_number(float(to_excel(value)))
    if isinstance(value, date):
        return normalize_formula_number(float(to_excel(value)))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return normalize_formula_number(float(value))
    return 0
