from __future__ import annotations

import json
import logging
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from io import BytesIO
from typing import Any
from urllib.parse import quote

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.expr import evaluate_table
from app.services.product_audit_service_v2 import record_product_audit_event_v2
from app.services.table_access_v2 import require_table_export_access
from app.services.table_store_provider_v2 import get_table_store_v2


logger = logging.getLogger(__name__)

MAX_EXCEL_EXPORT_ROWS = 5_000
MAX_EXCEL_EXPORT_COLUMNS = 100
EXCEL_MIME_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_MAX_CELL_TEXT_LENGTH = 32_767
_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_INVALID_SHEET_CHARS = re.compile(r"[\\/*?:\[\]]")
_NUMBER_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")


class ExcelExportError(ValueError):
    def __init__(
        self,
        error_type: str,
        message: str,
        *,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.error_type = error_type
        self.status_code = status_code
        self.details = details or {}


@dataclass(frozen=True, slots=True)
class ExcelExportArtifactV2:
    content: bytes
    filename: str
    source_version: int
    workspace_id: str | None
    row_count: int
    column_count: int

    @property
    def content_disposition(self) -> str:
        ascii_name = self.filename.encode("ascii", "ignore").decode("ascii")
        ascii_name = _sanitize_filename(ascii_name or "table-export.xlsx")
        encoded_name = quote(self.filename, safe="")
        return (
            f'attachment; filename="{ascii_name}"; '
            f"filename*=UTF-8''{encoded_name}"
        )


def _sanitize_text(value: str) -> str:
    return ILLEGAL_CHARACTERS_RE.sub("", value)[:_MAX_CELL_TEXT_LENGTH]


def _sanitize_filename(value: str) -> str:
    sanitized = _INVALID_FILENAME_CHARS.sub("_", str(value or ""))
    sanitized = " ".join(sanitized.split()).strip(" .")
    return sanitized[:120] or "table-export.xlsx"


def _export_filename(table_name: str, source_version: int) -> str:
    stem = _sanitize_filename(table_name or "table")
    if stem.lower().endswith(".xlsx"):
        stem = stem[:-5].rstrip(" .") or "table"
    return _sanitize_filename(f"{stem}-v{source_version}.xlsx")


def _worksheet_title(table_name: str) -> str:
    title = _INVALID_SHEET_CHARS.sub("_", str(table_name or ""))
    title = _sanitize_text(title).strip().strip("'")
    return title[:31] or "Sheet1"


def _ordered_columns(table: dict[str, Any]) -> list[dict[str, Any]]:
    columns = [column for column in table.get("columns", []) if isinstance(column, dict)]
    by_id = {
        str(column.get("id")): column
        for column in columns
        if str(column.get("id") or "").strip()
    }
    ordered: list[dict[str, Any]] = []
    seen: set[int] = set()
    for column_id in table.get("columnOrder", []) or []:
        column = by_id.get(str(column_id))
        if column is None or id(column) in seen:
            continue
        ordered.append(column)
        seen.add(id(column))
    for column in columns:
        if id(column) in seen:
            continue
        ordered.append(column)
        seen.add(id(column))
    return ordered


def _normalize_color(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    color = value.strip().lstrip("#")
    if len(color) == 3 and re.fullmatch(r"[0-9a-fA-F]{3}", color):
        color = "".join(char * 2 for char in color)
    if len(color) == 6 and re.fullmatch(r"[0-9a-fA-F]{6}", color):
        return "FF" + color.upper()
    if len(color) == 8 and re.fullmatch(r"[0-9a-fA-F]{8}", color):
        return color.upper()
    return None


def _border_side(value: Any) -> Side:
    if not isinstance(value, dict):
        return Side()
    style = str(value.get("style") or "").strip().lower()
    width = value.get("widthPx")
    try:
        width_number = float(width)
    except (TypeError, ValueError):
        width_number = 1.0
    if style == "double":
        excel_style = "double"
    elif style in {"dotted", "dashed", "dashdot", "dashdotdot"}:
        excel_style = {
            "dotted": "dotted",
            "dashed": "dashed",
            "dashdot": "dashDot",
            "dashdotdot": "dashDotDot",
        }[style]
    elif style in {"solid", "thin", "medium", "thick"}:
        if style != "solid":
            excel_style = style
        elif width_number >= 3:
            excel_style = "thick"
        elif width_number >= 2:
            excel_style = "medium"
        else:
            excel_style = "thin"
    else:
        return Side()
    color = _normalize_color(value.get("color")) or "FF000000"
    return Side(style=excel_style, color=color)


def _column_style(column: dict[str, Any]) -> dict[str, Any]:
    column_format = column.get("format")
    if not isinstance(column_format, dict):
        column_format = {}
    decorations = column_format.get("textDecoration") or []
    if isinstance(decorations, str):
        decorations = [decorations]
    font_size = column_format.get("excelFontSizePt")
    if font_size is None and column_format.get("fontSizePx") is not None:
        try:
            font_size = float(column_format["fontSizePx"]) * 72 / 96
        except (TypeError, ValueError):
            font_size = None
    try:
        font_size = max(1.0, min(float(font_size), 409.0)) if font_size is not None else None
    except (TypeError, ValueError):
        font_size = None
    font = Font(
        name=str(column_format.get("fontFamily") or "")[:64] or None,
        size=font_size,
        bold=column_format.get("fontWeight") == "bold",
        italic=column_format.get("fontStyle") == "italic",
        underline="single" if "underline" in decorations else None,
        strike="line-through" in decorations,
        color=_normalize_color(column_format.get("textColor")),
    )
    horizontal = str(column_format.get("horizontalAlign") or "").strip()
    vertical = str(column_format.get("verticalAlign") or "").strip()
    horizontal = horizontal if horizontal in {
        "general", "left", "center", "right", "fill", "justify",
        "centerContinuous", "distributed",
    } else None
    if vertical == "middle":
        vertical = "center"
    vertical = vertical if vertical in {
        "top", "center", "bottom", "justify", "distributed",
    } else None
    fill_color = _normalize_color(column_format.get("backgroundColor"))
    border_meta = column_format.get("border")
    border_meta = border_meta if isinstance(border_meta, dict) else {}
    return {
        "format": column_format,
        "font": font,
        "alignment": Alignment(
            horizontal=horizontal,
            vertical=vertical,
            wrap_text=bool(column_format.get("wrapText")),
        ),
        "fill": PatternFill(fill_type="solid", fgColor=fill_color) if fill_color else PatternFill(),
        "border": Border(
            left=_border_side(border_meta.get("left")),
            right=_border_side(border_meta.get("right")),
            top=_border_side(border_meta.get("top")),
            bottom=_border_side(border_meta.get("bottom")),
        ),
    }


def _parse_date(value: str) -> date | datetime | None:
    candidate = value.strip()
    if not candidate:
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", candidate):
            return date.fromisoformat(candidate)
        parsed = datetime.fromisoformat(candidate.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _coerce_cell_value(value: Any, column: dict[str, Any]) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (dict, list)):
        return _sanitize_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return _sanitize_text(str(value))
        return value
    if isinstance(value, (date, datetime)):
        if isinstance(value, datetime) and value.tzinfo is not None:
            return value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    text = _sanitize_text(str(value))
    value_type = column.get("result_type") if column.get("type") == "formula" else column.get("type")
    if value_type == "date":
        parsed_date = _parse_date(text)
        if parsed_date is not None:
            return parsed_date
    if value_type == "number" and _NUMBER_RE.fullmatch(text.strip()):
        try:
            number = float(text)
        except ValueError:
            pass
        else:
            if math.isfinite(number):
                return int(number) if number.is_integer() else number
    if value_type == "boolean":
        normalized = text.strip().lower()
        if normalized in {"true", "1"}:
            return True
        if normalized in {"false", "0"}:
            return False
    return text


def _excel_metadata(table: dict[str, Any]) -> dict[str, Any]:
    view = table.get("view") if isinstance(table.get("view"), dict) else {}
    meta = table.get("meta") if isinstance(table.get("meta"), dict) else {}
    view_excel = view.get("excel") if isinstance(view.get("excel"), dict) else None
    meta_excel = meta.get("excel") if isinstance(meta.get("excel"), dict) else None
    return view_excel or meta_excel or {}


def build_excel_workbook_v2(
    table: dict[str, Any],
    *,
    max_rows: int = MAX_EXCEL_EXPORT_ROWS,
    max_columns: int = MAX_EXCEL_EXPORT_COLUMNS,
) -> tuple[bytes, int, int]:
    columns = _ordered_columns(table)
    rows = [row for row in table.get("rows", []) if isinstance(row, dict)]
    if not columns:
        raise ExcelExportError(
            "empty_table_schema",
            "表格没有可导出的列",
            status_code=422,
        )
    if len(rows) > max_rows or len(columns) > max_columns:
        raise ExcelExportError(
            "export_too_large",
            f"表格超过同步导出限制：最多 {max_rows} 行、{max_columns} 列",
            status_code=422,
            details={
                "rowCount": len(rows),
                "columnCount": len(columns),
                "maxRows": max_rows,
                "maxColumns": max_columns,
            },
        )

    metadata = _excel_metadata(table)
    table_meta = table.get("meta") if isinstance(table.get("meta"), dict) else {}
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = _worksheet_title(str(table_meta.get("name") or "Sheet1"))
    worksheet.sheet_view.showGridLines = True

    header_fill = PatternFill(fill_type="solid", fgColor="FF1F4E78")
    header_font = Font(name="Aptos", size=11, bold=True, color="FFFFFFFF")
    header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    header_border = Border(bottom=Side(style="thin", color="FFB4C6E7"))
    worksheet.row_dimensions[1].height = 24

    styles: list[dict[str, Any]] = []
    for column_index, column in enumerate(columns, start=1):
        header = worksheet.cell(
            row=1,
            column=column_index,
            value=_sanitize_text(str(column.get("title") or column.get("key") or column.get("id") or "")),
        )
        header.data_type = "s"
        header.fill = header_fill
        header.font = header_font
        header.alignment = header_alignment
        header.border = header_border

        style = _column_style(column)
        styles.append(style)
        column_format = style["format"]
        width = column_format.get("excelColumnWidth")
        if width is None and column_format.get("widthPx") is not None:
            try:
                width = (float(column_format["widthPx"]) - 5) / 7
            except (TypeError, ValueError):
                width = None
        if width is not None:
            try:
                worksheet.column_dimensions[get_column_letter(column_index)].width = max(
                    1.0, min(float(width), 255.0)
                )
            except (TypeError, ValueError):
                pass
        else:
            worksheet.column_dimensions[get_column_letter(column_index)].width = 16
        worksheet.column_dimensions[get_column_letter(column_index)].hidden = bool(
            column_format.get("hidden")
        )

    for row_index, row in enumerate(rows, start=2):
        cells = row.get("cells") if isinstance(row.get("cells"), dict) else row
        row_format = row.get("format") if isinstance(row.get("format"), dict) else {}
        height = row_format.get("excelRowHeight")
        if height is None and row_format.get("heightPx") is not None:
            try:
                height = float(row_format["heightPx"]) * 72 / 96
            except (TypeError, ValueError):
                height = None
        if height is not None:
            try:
                worksheet.row_dimensions[row_index].height = max(1.0, min(float(height), 409.0))
            except (TypeError, ValueError):
                pass
        worksheet.row_dimensions[row_index].hidden = bool(row_format.get("hidden"))

        for column_index, (column, style) in enumerate(zip(columns, styles), start=1):
            key = str(column.get("key") or "")
            override = (row_format.get("cellFormats") or {}).get(key)
            if isinstance(override, dict):
                effective_format = {**style["format"], **override}
                if "fontSizePx" in override:
                    effective_format.pop("excelFontSizePt", None)
                style = _column_style({**column, "format": effective_format})
            value = _coerce_cell_value(cells.get(key), column)
            cell = worksheet.cell(row=row_index, column=column_index)
            cell.value = value
            if isinstance(value, str):
                cell.data_type = "s"
            cell.font = style["font"]
            cell.alignment = style["alignment"]
            cell.fill = style["fill"]
            cell.border = style["border"]
            number_format = style["format"].get("numberFormat", style["format"].get("excelNumberFormat"))
            if isinstance(number_format, str) and number_format:
                cell.number_format = number_format[:255]
            elif isinstance(value, datetime):
                cell.number_format = "yyyy-mm-dd hh:mm:ss"
            elif isinstance(value, date):
                cell.number_format = "yyyy-mm-dd"

    frozen_rows = 1
    frozen_columns = 0
    freeze_pane = metadata.get("freezePane")
    if isinstance(freeze_pane, dict):
        try:
            frozen_rows = max(1, int(freeze_pane.get("frozenRows") or 0))
        except (TypeError, ValueError):
            frozen_rows = 1
        try:
            frozen_columns = max(0, int(freeze_pane.get("frozenColumns") or 0))
        except (TypeError, ValueError):
            frozen_columns = 0
    frozen_rows = min(frozen_rows, len(rows) + 1)
    frozen_columns = min(frozen_columns, max(0, len(columns) - 1))
    worksheet.freeze_panes = f"{get_column_letter(frozen_columns + 1)}{frozen_rows + 1}"
    worksheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{len(rows) + 1}"

    output = BytesIO()
    workbook.save(output)
    return output.getvalue(), len(rows), len(columns)


def export_table_xlsx_v2(
    table_id: str,
    *,
    actor_user_id: str,
) -> ExcelExportArtifactV2:
    state = get_table_store_v2().get_state(table_id)
    if state is None:
        raise ExcelExportError(
            "table_not_found",
            f"表格不存在: {table_id}",
            status_code=404,
        )
    denied = require_table_export_access(state, actor_user_id)
    if denied is not None:
        raise ExcelExportError(
            "permission_denied",
            denied.content,
            status_code=403,
        )
    table = state.get("table")
    if not isinstance(table, dict):
        raise ExcelExportError(
            "invalid_table_snapshot",
            "表格快照无效，无法导出",
            status_code=422,
        )
    source_version = int(table.get("version") or state.get("version") or 1)
    try:
        evaluated_table = evaluate_table(table)
    except (TypeError, ValueError) as exc:
        raise ExcelExportError(
            "formula_evaluation_failed",
            f"公式计算失败，无法导出: {exc}",
            status_code=422,
        ) from exc
    content, row_count, column_count = build_excel_workbook_v2(evaluated_table)
    source = state.get("source") if isinstance(state.get("source"), dict) else {}
    workspace_id = str(source.get("workspaceId") or "").strip() or None
    table_meta = table.get("meta") if isinstance(table.get("meta"), dict) else {}
    filename = _export_filename(str(table_meta.get("name") or table_id), source_version)
    artifact = ExcelExportArtifactV2(
        content=content,
        filename=filename,
        source_version=source_version,
        workspace_id=workspace_id,
        row_count=row_count,
        column_count=column_count,
    )
    try:
        record_product_audit_event_v2(
            action="table.export.generated",
            actor_user_id=actor_user_id,
            workspace_id=workspace_id,
            table_id=table_id,
            payload={
                "sourceVersion": source_version,
                "rowCount": row_count,
                "columnCount": column_count,
                "fileSize": len(content),
                "filename": filename,
            },
        )
    except Exception:
        logger.exception("failed to persist table export audit event")
    return artifact
