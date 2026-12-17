from __future__ import annotations

import re
from typing import Any

from openpyxl.cell.cell import Cell
from openpyxl.utils.cell import coordinate_to_tuple, get_column_letter, range_boundaries


WINDOWS_FILE_PATH_PATTERN = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\)")


def hyperlink_target_metadata(target: Any) -> dict[str, Any]:
    target_text = str(target or "").strip()
    if not target_text:
        return {}
    lower_target = target_text.lower()
    if lower_target.startswith(("http://", "https://")):
        return {"targetKind": "web", "safeToOpen": True}
    if lower_target.startswith("mailto:"):
        return {"targetKind": "email", "safeToOpen": True}
    if lower_target.startswith("tel:"):
        return {"targetKind": "phone", "safeToOpen": True}
    if lower_target.startswith("file:") or WINDOWS_FILE_PATH_PATTERN.match(target_text):
        return {"targetKind": "file", "safeToOpen": False, "unsupportedReason": "local_file_link"}
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", target_text):
        return {
            "targetKind": "unsupportedProtocol",
            "safeToOpen": False,
            "unsupportedReason": "unsupported_protocol",
        }
    if target_text.startswith(("./", "../", ".\\", "..\\")) or "/" in target_text or "\\" in target_text:
        return {
            "targetKind": "relativeFile",
            "safeToOpen": False,
            "unsupportedReason": "relative_file_link",
        }
    return {
        "targetKind": "relative",
        "safeToOpen": False,
        "unsupportedReason": "relative_or_unknown_link",
    }


def parse_hyperlink_location(location: str, current_sheet_name: str) -> dict[str, Any] | None:
    normalized = str(location or "").strip()
    if not normalized:
        return None
    if normalized.startswith("#"):
        normalized = normalized[1:].strip()
    if not normalized:
        return None
    sheet_name = current_sheet_name
    reference = normalized
    if "!" in normalized:
        sheet_part, reference = normalized.rsplit("!", 1)
        sheet_part = sheet_part.strip()
        if sheet_part.startswith("'") and sheet_part.endswith("'"):
            sheet_part = sheet_part[1:-1].replace("''", "'")
        if sheet_part:
            sheet_name = sheet_part
    reference = reference.strip().replace("$", "")
    if not reference:
        return None
    try:
        if ":" in reference:
            min_col, min_row, _, _ = range_boundaries(reference)
            row, col = min_row, min_col
        else:
            row, col = coordinate_to_tuple(reference)
    except ValueError:
        return None
    return {
        "sheetName": sheet_name,
        "cell": f"{get_column_letter(col)}{row}",
        "row": row,
        "col": col,
        "isCurrentSheet": sheet_name == current_sheet_name,
    }


def hyperlink_infos(rows: list[Any], current_sheet_name: str) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for row in rows:
        for cell in row:
            if not isinstance(cell, Cell):
                continue
            hyperlink = getattr(cell, "hyperlink", None)
            if hyperlink is None:
                continue
            info = {
                "cell": cell.coordinate,
                "row": cell.row,
                "col": cell.column,
                "target": str(getattr(hyperlink, "target", "") or "")[:500],
            }
            info.update(hyperlink_target_metadata(info["target"]))
            location = str(getattr(hyperlink, "location", "") or "")
            tooltip = str(getattr(hyperlink, "tooltip", "") or "")
            if location:
                info["location"] = location[:500]
                parsed_location = parse_hyperlink_location(location, current_sheet_name)
                if parsed_location and not parsed_location["isCurrentSheet"]:
                    info["targetKind"] = "internalCrossSheet"
                    info["safeToOpen"] = False
                    info["unsupportedReason"] = "cross_sheet_internal_link"
            if tooltip:
                info["tooltip"] = tooltip[:200]
            result.append(info)
    return result


def hyperlink_summary_scheme(hyperlink: dict[str, Any], target_kind: str) -> str:
    target = str(hyperlink.get("target") or "").strip()
    match = re.match(r"^([A-Za-z][A-Za-z0-9+.-]*):", target)
    if match:
        return match.group(1).lower()
    if target_kind in {"internal", "internalCrossSheet"} or hyperlink.get("location"):
        return "internal"
    if target_kind in {"file", "relativeFile"}:
        return "file" if WINDOWS_FILE_PATH_PATTERN.match(target) else "relative"
    return "none"


def hyperlink_summary(hyperlinks: list[dict[str, Any]]) -> dict[str, Any]:
    by_kind: dict[str, int] = {}
    by_scheme: dict[str, int] = {}
    by_unsupported_reason: dict[str, int] = {}
    unsafe_count = 0
    for hyperlink in hyperlinks:
        target_kind = str(hyperlink.get("targetKind") or ("internal" if hyperlink.get("location") else "unknown"))
        by_kind[target_kind] = by_kind.get(target_kind, 0) + 1
        scheme = hyperlink_summary_scheme(hyperlink, target_kind)
        by_scheme[scheme] = by_scheme.get(scheme, 0) + 1
        if hyperlink.get("safeToOpen") is False:
            unsafe_count += 1
        unsupported_reason = str(hyperlink.get("unsupportedReason") or "")
        if unsupported_reason:
            by_unsupported_reason[unsupported_reason] = by_unsupported_reason.get(unsupported_reason, 0) + 1
    return {
        "total": len(hyperlinks),
        "safeToOpenCount": len(hyperlinks) - unsafe_count,
        "unsafeCount": unsafe_count,
        "byTargetKind": dict(sorted(by_kind.items())),
        "byScheme": dict(sorted(by_scheme.items())),
        "byUnsupportedReason": dict(sorted(by_unsupported_reason.items())),
    }
