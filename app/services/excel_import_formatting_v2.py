from __future__ import annotations

import xml.etree.ElementTree as ET
import re
from typing import Any

from openpyxl.cell.cell import Cell
from openpyxl.styles.colors import COLOR_INDEX
from openpyxl.styles.numbers import FORMAT_GENERAL, is_date_format
from openpyxl.utils.cell import coordinate_to_tuple, get_column_letter, range_boundaries


DEFAULT_EXCEL_COLUMN_WIDTH = 8.43
DEFAULT_EXCEL_FONT_SIZE_PT = 11.0
DEFAULT_EXCEL_FONT_NAME = "calibri"
EXCEL_BORDER_STYLES: dict[str, tuple[str, int]] = {
    "hair": ("solid", 1),
    "thin": ("solid", 1),
    "medium": ("solid", 2),
    "thick": ("solid", 3),
    "dotted": ("dotted", 1),
    "dashdot": ("dashed", 1),
    "dashdotdot": ("dashed", 1),
    "dashed": ("dashed", 1),
    "mediumdashdot": ("dashed", 2),
    "mediumdashdotdot": ("dashed", 2),
    "mediumdashed": ("dashed", 2),
    "slantdashdot": ("dashed", 2),
    "double": ("double", 3),
}
EXCEL_FILL_PATTERN_TYPES: dict[str, str] = {
    "darkdown": "diagonal-down",
    "darkgrid": "grid",
    "darkhorizontal": "horizontal",
    "darktrellis": "trellis",
    "darkup": "diagonal-up",
    "darkvertical": "vertical",
    "gray0625": "dots",
    "gray125": "dots",
    "lightdown": "diagonal-down",
    "lightgrid": "grid",
    "lighthorizontal": "horizontal",
    "lighttrellis": "trellis",
    "lightup": "diagonal-up",
    "lightvertical": "vertical",
    "mediumgray": "dots",
}
THEME_COLOR_ORDER = [
    "lt1",
    "dk1",
    "lt2",
    "dk2",
    "accent1",
    "accent2",
    "accent3",
    "accent4",
    "accent5",
    "accent6",
    "hlink",
    "folHlink",
]

def excel_column_width_to_px(width: float) -> int:
    # Excel width is roughly the count of default-font characters.
    return max(48, min(420, int(round(width * 7 + 5))))


def excel_row_height_to_px(height: float) -> int:
    # Excel row height is stored in points; CSS pixels are approximately 96/72 points.
    return max(20, min(240, int(round(height * 4 / 3))))


def is_meaningful_number_format(format_code: Any) -> bool:
    if not isinstance(format_code, str):
        return False
    normalized = format_code.strip()
    return bool(normalized) and normalized.lower() != FORMAT_GENERAL.lower()


def classify_excel_number_format(format_code: str) -> str:
    normalized = format_code.strip()
    lowered = normalized.lower()
    if is_date_format(normalized):
        return "date"
    if "%" in normalized:
        return "percent"
    if any(symbol in normalized for symbol in ("¥", "$", "€", "£")) or "currency" in lowered:
        return "currency"
    if any(token in lowered for token in ("0", "#", "?")):
        return "number"
    return "custom"


def normalize_excel_horizontal_alignment(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    if normalized in {"left", "center", "right"}:
        return normalized
    if normalized == "centercontinuous":
        return "center"
    return None


def normalize_excel_vertical_alignment(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    if normalized == "center":
        return "middle"
    if normalized in {"top", "bottom"}:
        return normalized
    return None


def rgb_hex_to_css(rgb: Any) -> str | None:
    if not isinstance(rgb, str):
        return None
    normalized = rgb.strip().lstrip("#")
    if len(normalized) == 8:
        normalized = normalized[2:]
    if len(normalized) != 6 or not re.fullmatch(r"[0-9A-Fa-f]{6}", normalized):
        return None
    return f"#{normalized.upper()}"


def apply_excel_tint(css_color: str, tint: Any) -> str:
    if not isinstance(tint, (int, float)) or abs(float(tint)) < 0.001:
        return css_color
    normalized = css_color.lstrip("#")
    channels = [int(normalized[index:index + 2], 16) for index in (0, 2, 4)]
    tint_value = max(-1.0, min(1.0, float(tint)))
    tinted: list[int] = []
    for channel in channels:
        if tint_value < 0:
            value = channel * (1 + tint_value)
        else:
            value = channel + (255 - channel) * tint_value
        tinted.append(max(0, min(255, round(value))))
    return "#" + "".join(f"{channel:02X}" for channel in tinted)


def workbook_theme_colors(workbook: Any) -> list[str | None]:
    loaded_theme = getattr(workbook, "loaded_theme", None)
    if not loaded_theme:
        return []
    try:
        root = ET.fromstring(loaded_theme)
    except ET.ParseError:
        return []

    theme_colors_by_name: dict[str, str] = {}
    for element in root.iter():
        tag_name = element.tag.rsplit("}", 1)[-1]
        if tag_name not in THEME_COLOR_ORDER:
            continue
        srgb_color = None
        system_color = None
        for child in element:
            child_tag = child.tag.rsplit("}", 1)[-1]
            if child_tag == "srgbClr":
                srgb_color = child.attrib.get("val")
                break
            if child_tag == "sysClr":
                system_color = child.attrib.get("lastClr")
        css_color = rgb_hex_to_css(srgb_color or system_color)
        if css_color is not None:
            theme_colors_by_name[tag_name] = css_color

    return [theme_colors_by_name.get(name) for name in THEME_COLOR_ORDER]


def excel_color_to_css(color: Any, theme_colors: list[str | None] | None = None) -> str | None:
    if color is None:
        return None
    color_type = getattr(color, "type", None)
    if color_type == "rgb":
        return rgb_hex_to_css(getattr(color, "rgb", None))
    if color_type == "indexed":
        indexed = getattr(color, "indexed", None)
        if isinstance(indexed, int) and 0 <= indexed < len(COLOR_INDEX):
            return rgb_hex_to_css(COLOR_INDEX[indexed])
        return None
    if color_type == "theme":
        theme_index = getattr(color, "theme", None)
        if not isinstance(theme_index, int) or theme_colors is None or theme_index >= len(theme_colors):
            return None
        css_color = theme_colors[theme_index]
        if css_color is None:
            return None
        return apply_excel_tint(css_color, getattr(color, "tint", None))
    return None


def excel_fill_color_to_css(cell: Cell, theme_colors: list[str | None] | None = None) -> str | None:
    if cell.fill.fill_type != "solid":
        return None
    return excel_color_to_css(cell.fill.fgColor, theme_colors)


def excel_fill_pattern(cell: Cell, theme_colors: list[str | None] | None = None) -> dict[str, str] | None:
    fill_type = cell.fill.fill_type
    if not isinstance(fill_type, str) or fill_type == "solid":
        return None
    normalized = fill_type.replace("_", "").strip().lower()
    pattern_type = EXCEL_FILL_PATTERN_TYPES.get(normalized)
    if pattern_type is None:
        return None
    fg_color = excel_color_to_css(cell.fill.fgColor, theme_colors) or "#000000"
    bg_color = excel_color_to_css(cell.fill.bgColor, theme_colors) or "#FFFFFF"
    return {"type": pattern_type, "fgColor": fg_color, "bgColor": bg_color}


def excel_font_size_pt(font_size: Any) -> float | None:
    if not isinstance(font_size, (int, float)):
        return None
    size = float(font_size)
    if size <= 0 or abs(size - DEFAULT_EXCEL_FONT_SIZE_PT) < 0.01:
        return None
    return size


def excel_font_size_to_px(font_size_pt: float) -> int:
    return max(1, round(font_size_pt * 96 / 72))


def excel_font_family(font_name: Any) -> str | None:
    if not isinstance(font_name, str):
        return None
    normalized = " ".join(font_name.strip().split())
    if not normalized or normalized.lower() == DEFAULT_EXCEL_FONT_NAME:
        return None
    if len(normalized) > 64 or not re.fullmatch(r"[\w .,'+\-()]+", normalized, re.UNICODE):
        return None
    return normalized


def excel_border_side(side: Any, theme_colors: list[str | None] | None = None) -> dict[str, Any] | None:
    border_style = getattr(side, "style", None)
    if not isinstance(border_style, str):
        return None
    normalized = border_style.replace("_", "").strip().lower()
    style_info = EXCEL_BORDER_STYLES.get(normalized)
    if style_info is None:
        return None
    css_style, width_px = style_info
    color = excel_color_to_css(getattr(side, "color", None), theme_colors) or "#000000"
    return {"style": css_style, "widthPx": width_px, "color": color}


def excel_border(cell: Cell, theme_colors: list[str | None] | None = None) -> dict[str, dict[str, Any]] | None:
    result: dict[str, dict[str, Any]] = {}
    for side_name in ("top", "right", "bottom", "left"):
        side = excel_border_side(getattr(cell.border, side_name, None), theme_colors)
        if side is not None:
            result[side_name] = side
    diagonal_side = excel_border_side(getattr(cell.border, "diagonal", None), theme_colors)
    if diagonal_side is not None and getattr(cell.border, "diagonalUp", False):
        result["diagonalUp"] = diagonal_side
    if diagonal_side is not None and getattr(cell.border, "diagonalDown", False):
        result["diagonalDown"] = diagonal_side
    return result or None


def column_format_for_import(
    *,
    original_col_index: int,
    data_start_index: int,
    max_row: int,
    style_info: dict[str, Any],
) -> dict[str, Any] | None:
    format_meta: dict[str, Any] = {}
    column_width = style_info.get("columnWidths", {}).get(original_col_index)
    if column_width is not None:
        format_meta["excelColumnWidth"] = column_width
        format_meta["widthPx"] = excel_column_width_to_px(column_width)
    if original_col_index in style_info.get("hiddenColumns", set()):
        format_meta["hidden"] = True

    number_format_rows: list[list[str | None]] = style_info.get("numberFormats", [])
    for row_index in range(data_start_index, max_row + 1):
        if row_index >= len(number_format_rows) or original_col_index >= len(number_format_rows[row_index]):
            continue
        format_code = number_format_rows[row_index][original_col_index]
        if not is_meaningful_number_format(format_code):
            continue
        assert isinstance(format_code, str)
        format_meta["excelNumberFormat"] = format_code
        format_meta["kind"] = classify_excel_number_format(format_code)
        break

    horizontal_alignment_rows: list[list[str | None]] = style_info.get("horizontalAlignments", [])
    for row_index in range(data_start_index, max_row + 1):
        if row_index >= len(horizontal_alignment_rows) or original_col_index >= len(horizontal_alignment_rows[row_index]):
            continue
        alignment = normalize_excel_horizontal_alignment(horizontal_alignment_rows[row_index][original_col_index])
        if alignment is None:
            continue
        format_meta["horizontalAlign"] = alignment
        break

    vertical_alignment_rows: list[list[str | None]] = style_info.get("verticalAlignments", [])
    for row_index in range(data_start_index, max_row + 1):
        if row_index >= len(vertical_alignment_rows) or original_col_index >= len(vertical_alignment_rows[row_index]):
            continue
        alignment = normalize_excel_vertical_alignment(vertical_alignment_rows[row_index][original_col_index])
        if alignment is None:
            continue
        format_meta["verticalAlign"] = alignment
        break

    wrap_text_rows: list[list[bool | None]] = style_info.get("wrapText", [])
    for row_index in range(data_start_index, max_row + 1):
        if row_index >= len(wrap_text_rows) or original_col_index >= len(wrap_text_rows[row_index]):
            continue
        if wrap_text_rows[row_index][original_col_index] is not True:
            continue
        format_meta["wrapText"] = True
        break

    font_color_rows: list[list[str | None]] = style_info.get("fontColors", [])
    for row_index in range(data_start_index, max_row + 1):
        if row_index >= len(font_color_rows) or original_col_index >= len(font_color_rows[row_index]):
            continue
        color = font_color_rows[row_index][original_col_index]
        if color is None:
            continue
        format_meta["textColor"] = color
        break

    fill_color_rows: list[list[str | None]] = style_info.get("fillColors", [])
    for row_index in range(data_start_index, max_row + 1):
        if row_index >= len(fill_color_rows) or original_col_index >= len(fill_color_rows[row_index]):
            continue
        color = fill_color_rows[row_index][original_col_index]
        if color is None:
            continue
        format_meta["backgroundColor"] = color
        break

    fill_pattern_rows: list[list[dict[str, str] | None]] = style_info.get("fillPatterns", [])
    for row_index in range(data_start_index, max_row + 1):
        if row_index >= len(fill_pattern_rows) or original_col_index >= len(fill_pattern_rows[row_index]):
            continue
        fill_pattern = fill_pattern_rows[row_index][original_col_index]
        if fill_pattern is None:
            continue
        format_meta["fillPattern"] = fill_pattern
        break

    font_bold_rows: list[list[bool | None]] = style_info.get("fontBold", [])
    for row_index in range(data_start_index, max_row + 1):
        if row_index >= len(font_bold_rows) or original_col_index >= len(font_bold_rows[row_index]):
            continue
        if font_bold_rows[row_index][original_col_index] is not True:
            continue
        format_meta["fontWeight"] = "bold"
        break

    font_italic_rows: list[list[bool | None]] = style_info.get("fontItalic", [])
    for row_index in range(data_start_index, max_row + 1):
        if row_index >= len(font_italic_rows) or original_col_index >= len(font_italic_rows[row_index]):
            continue
        if font_italic_rows[row_index][original_col_index] is not True:
            continue
        format_meta["fontStyle"] = "italic"
        break

    font_size_rows: list[list[float | None]] = style_info.get("fontSizes", [])
    for row_index in range(data_start_index, max_row + 1):
        if row_index >= len(font_size_rows) or original_col_index >= len(font_size_rows[row_index]):
            continue
        font_size_pt = font_size_rows[row_index][original_col_index]
        if font_size_pt is None:
            continue
        format_meta["excelFontSizePt"] = font_size_pt
        format_meta["fontSizePx"] = excel_font_size_to_px(font_size_pt)
        break

    text_decoration: list[str] = []
    font_underline_rows: list[list[bool | None]] = style_info.get("fontUnderline", [])
    for row_index in range(data_start_index, max_row + 1):
        if row_index >= len(font_underline_rows) or original_col_index >= len(font_underline_rows[row_index]):
            continue
        if font_underline_rows[row_index][original_col_index] is not True:
            continue
        text_decoration.append("underline")
        break

    font_strike_rows: list[list[bool | None]] = style_info.get("fontStrike", [])
    for row_index in range(data_start_index, max_row + 1):
        if row_index >= len(font_strike_rows) or original_col_index >= len(font_strike_rows[row_index]):
            continue
        if font_strike_rows[row_index][original_col_index] is not True:
            continue
        text_decoration.append("line-through")
        break

    if text_decoration:
        format_meta["textDecoration"] = text_decoration

    font_family_rows: list[list[str | None]] = style_info.get("fontFamilies", [])
    for row_index in range(data_start_index, max_row + 1):
        if row_index >= len(font_family_rows) or original_col_index >= len(font_family_rows[row_index]):
            continue
        font_family = font_family_rows[row_index][original_col_index]
        if font_family is None:
            continue
        format_meta["fontFamily"] = font_family
        break

    border_rows: list[list[dict[str, Any] | None]] = style_info.get("borders", [])
    for row_index in range(data_start_index, max_row + 1):
        if row_index >= len(border_rows) or original_col_index >= len(border_rows[row_index]):
            continue
        border = border_rows[row_index][original_col_index]
        if border is None:
            continue
        format_meta["border"] = border
        break

    return format_meta or None


def row_format_for_import(
    *,
    original_row_index: int,
    style_info: dict[str, Any],
) -> dict[str, Any] | None:
    format_meta: dict[str, Any] = {}
    if original_row_index in style_info.get("hiddenRows", set()):
        format_meta["hidden"] = True
    height = style_info.get("rowHeights", {}).get(original_row_index)
    if height is not None:
        format_meta["excelRowHeight"] = height
        format_meta["heightPx"] = excel_row_height_to_px(height)
    return format_meta or None


def freeze_pane_info(freeze_panes: Any) -> dict[str, int] | None:
    if not freeze_panes:
        return None
    if not isinstance(freeze_panes, str):
        freeze_panes = getattr(freeze_panes, "coordinate", None)
    if not freeze_panes or str(freeze_panes).upper() == "A1":
        return None
    row, col = coordinate_to_tuple(str(freeze_panes))
    frozen_rows = max(0, row - 1)
    frozen_columns = max(0, col - 1)
    if not frozen_rows and not frozen_columns:
        return None
    return {
        "frozenRows": frozen_rows,
        "frozenColumns": frozen_columns,
    }


def auto_filter_info(auto_filter: Any) -> dict[str, Any] | None:
    ref = getattr(auto_filter, "ref", None)
    if not ref:
        return None
    filter_columns = list(getattr(auto_filter, "filterColumn", []) or [])
    sort_state = getattr(auto_filter, "sortState", None)
    sort_conditions = list(getattr(sort_state, "sortCondition", []) or []) if sort_state else []
    try:
        min_col, min_row, max_col, max_row = range_boundaries(str(ref))
    except ValueError:
        info: dict[str, Any] = {"ref": str(ref)}
    else:
        info = {
            "ref": str(ref),
            "startRow": min_row,
            "endRow": max_row,
            "startCol": min_col,
            "endCol": max_col,
        }
    if filter_columns:
        info["filterColumnCount"] = len(filter_columns)
        parsed_filter_columns: list[dict[str, Any]] = []
        for filter_column in filter_columns:
            col_id = getattr(filter_column, "colId", None)
            try:
                col_offset = int(col_id)
            except (TypeError, ValueError):
                col_offset = None
            parsed_filter: dict[str, Any] = {"colId": col_id}
            if col_offset is not None and "startCol" in info:
                excel_col = int(info["startCol"]) + col_offset
                parsed_filter["col"] = excel_col
                parsed_filter["columnLetter"] = get_column_letter(excel_col)
            filters = getattr(filter_column, "filters", None)
            if filters is not None:
                values = [str(value) for value in list(getattr(filters, "filter", []) or [])]
                if values:
                    parsed_filter["values"] = values[:20]
                    parsed_filter["valueCount"] = len(values)
                if getattr(filters, "blank", None) is not None:
                    parsed_filter["blank"] = bool(getattr(filters, "blank"))
                date_group_items = list(getattr(filters, "dateGroupItem", []) or [])
                if date_group_items:
                    parsed_filter["dateGroupItems"] = [
                        {
                            key: value
                            for key in ("year", "month", "day", "hour", "minute", "second", "dateTimeGrouping")
                            if (value := getattr(date_group_item, key, None)) is not None
                        }
                        for date_group_item in date_group_items[:20]
                    ]
                    parsed_filter["dateGroupItemCount"] = len(date_group_items)
            custom_filters = getattr(filter_column, "customFilters", None)
            if custom_filters is not None:
                custom_filter_items = list(getattr(custom_filters, "customFilter", []) or [])
                if custom_filter_items:
                    parsed_filter["customFilters"] = [
                        {
                            key: str(value)
                            for key in ("operator", "val")
                            if (value := getattr(custom_filter, key, None)) is not None
                        }
                        for custom_filter in custom_filter_items[:20]
                    ]
                    parsed_filter["customFilterCount"] = len(custom_filter_items)
                if getattr(custom_filters, "_and", None) is not None:
                    parsed_filter["customFiltersAnd"] = bool(getattr(custom_filters, "_and"))
            dynamic_filter = getattr(filter_column, "dynamicFilter", None)
            if dynamic_filter is not None:
                dynamic_info = {
                    key: str(value)
                    for key in ("type", "val", "valIso", "maxVal", "maxValIso")
                    if (value := getattr(dynamic_filter, key, None)) is not None
                }
                if dynamic_info:
                    parsed_filter["dynamicFilter"] = dynamic_info
            top10_filter = getattr(filter_column, "top10", None)
            if top10_filter is not None:
                top10_info = {
                    key: value
                    for key in ("top", "percent", "val", "filterVal")
                    if (value := getattr(top10_filter, key, None)) is not None
                }
                if top10_info:
                    parsed_filter["top10"] = top10_info
            parsed_filter_columns.append(parsed_filter)
        if parsed_filter_columns:
            info["filterColumns"] = parsed_filter_columns
    if sort_conditions:
        info["sortConditionCount"] = len(sort_conditions)
        parsed_sort_conditions: list[dict[str, Any]] = []
        for sort_condition in sort_conditions:
            parsed_sort = {
                "ref": str(getattr(sort_condition, "ref", "") or ""),
                "descending": bool(getattr(sort_condition, "descending", False)),
            }
            sort_by = getattr(sort_condition, "sortBy", None)
            if sort_by:
                parsed_sort["sortBy"] = str(sort_by)
            parsed_sort_conditions.append(parsed_sort)
        if parsed_sort_conditions:
            info["sortConditions"] = parsed_sort_conditions
    return info


def auto_filter_warning_summary(auto_filter_info: dict[str, Any]) -> dict[str, Any]:
    filter_columns = list(auto_filter_info.get("filterColumns") or [])
    sort_conditions = list(auto_filter_info.get("sortConditions") or [])
    filtered_column_letters = [
        str(column_letter)
        for filter_column in filter_columns
        if (column_letter := filter_column.get("columnLetter"))
    ]
    sort_refs = [
        str(sort_ref)
        for sort_condition in sort_conditions
        if (sort_ref := sort_condition.get("ref"))
    ]
    filter_kind_counts = {
        "values": 0,
        "blank": 0,
        "dateGroup": 0,
        "custom": 0,
        "dynamic": 0,
        "top10": 0,
    }
    value_filter_total = 0
    date_group_total = 0
    custom_filter_total = 0
    for filter_column in filter_columns:
        if filter_column.get("values"):
            filter_kind_counts["values"] += 1
        value_count = filter_column.get("valueCount")
        if isinstance(value_count, (int, float)):
            value_filter_total += int(value_count)
        if filter_column.get("blank"):
            filter_kind_counts["blank"] += 1
        if filter_column.get("dateGroupItems"):
            filter_kind_counts["dateGroup"] += 1
        date_group_count = filter_column.get("dateGroupItemCount")
        if isinstance(date_group_count, (int, float)):
            date_group_total += int(date_group_count)
        if filter_column.get("customFilters"):
            filter_kind_counts["custom"] += 1
        custom_filter_count = filter_column.get("customFilterCount")
        if isinstance(custom_filter_count, (int, float)):
            custom_filter_total += int(custom_filter_count)
        if filter_column.get("dynamicFilter"):
            filter_kind_counts["dynamic"] += 1
        if filter_column.get("top10"):
            filter_kind_counts["top10"] += 1
    descending_sort_count = sum(1 for sort_condition in sort_conditions if sort_condition.get("descending"))
    return {
        "filterColumnCount": int(auto_filter_info.get("filterColumnCount") or 0),
        "sortConditionCount": int(auto_filter_info.get("sortConditionCount") or 0),
        "filteredColumnLetters": filtered_column_letters[:20],
        "sortRefs": sort_refs[:20],
        "filterKindCounts": {key: value for key, value in filter_kind_counts.items() if value},
        "valueFilterTotal": value_filter_total,
        "dateGroupItemTotal": date_group_total,
        "customFilterTotal": custom_filter_total,
        "descendingSortCount": descending_sort_count,
    }


def merged_cell_infos(merged_ranges: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for merged_range in merged_ranges:
        result.append(
            {
                "ref": str(merged_range),
                "startRow": merged_range.min_row,
                "endRow": merged_range.max_row,
                "startCol": merged_range.min_col,
                "endCol": merged_range.max_col,
            }
        )
    return result


def merged_cell_summary(merged_ranges: Any) -> dict[str, Any]:
    total = 0
    single_row_count = 0
    single_column_count = 0
    multi_row_count = 0
    multi_column_count = 0
    max_row_span = 0
    max_column_span = 0
    max_cell_span = 0
    covered_cell_total = 0
    covered_non_anchor_cell_total = 0
    for merged_range in merged_ranges:
        total += 1
        row_span = max(1, int(getattr(merged_range, "max_row", 0)) - int(getattr(merged_range, "min_row", 0)) + 1)
        column_span = max(1, int(getattr(merged_range, "max_col", 0)) - int(getattr(merged_range, "min_col", 0)) + 1)
        cell_span = row_span * column_span
        if row_span == 1:
            single_row_count += 1
        else:
            multi_row_count += 1
        if column_span == 1:
            single_column_count += 1
        else:
            multi_column_count += 1
        max_row_span = max(max_row_span, row_span)
        max_column_span = max(max_column_span, column_span)
        max_cell_span = max(max_cell_span, cell_span)
        covered_cell_total += cell_span
        covered_non_anchor_cell_total += max(0, cell_span - 1)
    return {
        "total": total,
        "singleRowCount": single_row_count,
        "singleColumnCount": single_column_count,
        "multiRowCount": multi_row_count,
        "multiColumnCount": multi_column_count,
        "maxRowSpan": max_row_span,
        "maxColumnSpan": max_column_span,
        "maxCellSpan": max_cell_span,
        "coveredCellTotal": covered_cell_total,
        "coveredNonAnchorCellTotal": covered_non_anchor_cell_total,
    }
