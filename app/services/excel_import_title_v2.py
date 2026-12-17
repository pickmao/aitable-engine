from __future__ import annotations

from typing import Any


def _value_at(matrix: Any, row_index: int, column_index: int) -> Any:
    if not isinstance(matrix, list) or row_index < 0 or row_index >= len(matrix):
        return None
    row = matrix[row_index]
    if not isinstance(row, list) or column_index < 0 or column_index >= len(row):
        return None
    return row[column_index]


def _is_title_text(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    text = value.strip()
    if not text or text.startswith("="):
        return False
    return 2 <= len(text) <= 160


def _merged_title_ref(
    merged_cells: list[dict[str, Any]],
    *,
    excel_row: int,
    excel_col: int,
) -> str | None:
    for merged in merged_cells:
        if (
            int(merged.get("startRow") or 0) == excel_row
            and int(merged.get("startCol") or 0) == excel_col
            and int(merged.get("endCol") or 0) > excel_col
        ):
            return str(merged.get("ref") or "") or None
    return None


def detect_excel_title_candidates(
    rows: list[list[Any]],
    style_info: dict[str, Any],
    *,
    min_row: int,
    header_index: int,
    min_col: int,
    max_col: int,
) -> dict[str, Any]:
    """Return deterministic title candidates from rows above the detected header.

    The importer already has values and style matrices in memory, so this avoids a
    second workbook parse and keeps title detection out of the model-call path.
    """

    if header_index <= min_row:
        return {
            "titleCandidates": [],
            "suggestedTableName": None,
            "confidence": "none",
        }

    merged_cells = style_info.get("mergedCells") if isinstance(style_info.get("mergedCells"), list) else []
    candidates: list[dict[str, Any]] = []
    for row_index in range(min_row, header_index):
        row = rows[row_index] if row_index < len(rows) and isinstance(rows[row_index], list) else []
        populated: list[tuple[int, str]] = []
        for column_index in range(min_col, max_col + 1):
            value = row[column_index] if column_index < len(row) else None
            if _is_title_text(value):
                populated.append((column_index, str(value).strip()))
            elif value not in (None, ""):
                populated.append((column_index, str(value).strip()))
        if len(populated) != 1:
            continue

        column_index, text = populated[0]
        if not _is_title_text(text):
            continue

        excel_row = row_index + 1
        excel_col = column_index + 1
        score = 0.58
        reasons = ["single_text_before_header"]
        merged_ref = _merged_title_ref(
            merged_cells,
            excel_row=excel_row,
            excel_col=excel_col,
        )
        if merged_ref:
            score += 0.22
            reasons.append("merged_across_columns")
        if _value_at(style_info.get("fontBold"), row_index, column_index):
            score += 0.07
            reasons.append("bold")
        alignment = str(_value_at(style_info.get("horizontalAlignments"), row_index, column_index) or "").lower()
        if alignment in {"center", "centercontinuous"}:
            score += 0.06
            reasons.append("centered")
        try:
            font_size = float(_value_at(style_info.get("fontSizes"), row_index, column_index) or 0)
        except (TypeError, ValueError):
            font_size = 0
        if font_size >= 14:
            score += 0.05
            reasons.append("large_font")
        if row_index == header_index - 1:
            score += 0.03
            reasons.append("adjacent_to_header")

        score = round(min(score, 0.99), 2)
        cell_ref = f"R{excel_row}C{excel_col}"
        candidates.append(
            {
                "value": text,
                "source": "merged_row" if merged_ref else "single_text_row",
                "cellRef": merged_ref or cell_ref,
                "confidence": score,
                "reasons": reasons,
            }
        )

    candidates.sort(
        key=lambda item: (
            -float(item.get("confidence") or 0),
            str(item.get("cellRef") or ""),
        )
    )
    selected = candidates[0] if candidates else None
    selected_confidence = float((selected or {}).get("confidence") or 0)
    confidence = "high" if selected_confidence >= 0.8 else "medium" if selected_confidence >= 0.65 else "none"
    return {
        "titleCandidates": candidates[:5],
        "suggestedTableName": selected.get("value") if selected and selected_confidence >= 0.8 else None,
        "confidence": confidence,
    }
