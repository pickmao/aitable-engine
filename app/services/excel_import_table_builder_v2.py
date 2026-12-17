from __future__ import annotations

from pathlib import Path
from typing import Any

from openpyxl.utils.cell import get_column_letter

from app.services.excel_import_contracts_v2 import ExcelImportError
from app.services.excel_import_diagnostics_v2 import (
    excel_import_diagnostics as _excel_import_diagnostics,
    warning as _warning,
    warning_summary as _warning_summary,
)
from app.services.excel_import_limits_v2 import (
    MAX_EXCEL_IMPORT_COLUMNS,
    MAX_EXCEL_IMPORT_ROWS,
)
from app.services.excel_import_table_shape_v2 import (
    apply_manual_bounds as _apply_manual_bounds,
    coerce_value_for_column_type as _coerce_value_for_column_type,
    column_key as _column_key,
    column_title as _column_title,
    conversion_failure_summary as _conversion_failure_summary,
    detect_header_index as _detect_header_index,
    find_used_bounds as _find_used_bounds,
    infer_column_type as _infer_column_type,
    is_empty as _is_empty,
    normalize_scalar as _normalize_scalar,
    slice_row_range as _slice_row_range,
)
from app.services.excel_import_formatting_v2 import (
    column_format_for_import as _column_format_for_import,
    row_format_for_import as _row_format_for_import,
)
from app.services.excel_import_hyperlinks_v2 import (
    parse_hyperlink_location as _parse_hyperlink_location,
)
from app.services.excel_import_title_v2 import detect_excel_title_candidates
from app.services.excel_import_validation_v2 import (
    DEFAULT_EXCEL_IMPORT_MERGE_CELL_STRATEGY,
    normalize_skip_rows as _normalize_skip_rows,
)


def build_table_from_excel_bytes(
    content: bytes,
    *,
    file_validator: Any,
    sheet_loader: Any,
    filename: str = "import.xlsx",
    table_name: str | None = None,
    sheet_name: str | None = None,
    header_row: int | None = None,
    start_row: int | None = None,
    end_row: int | None = None,
    start_col: int | None = None,
    end_col: int | None = None,
    skip_rows: int | None = None,
    column_type_overrides: list[str] | None = None,
    merge_cell_strategy: str = DEFAULT_EXCEL_IMPORT_MERGE_CELL_STRATEGY,
) -> tuple[dict[str, Any], dict[str, Any]]:
    file_validator(content, filename)

    selected_sheet_name, sheet_names, raw_rows, style_info, warnings = sheet_loader(
        content,
        sheet_name=sheet_name,
        merge_cell_strategy=merge_cell_strategy,
    )
    bounds = _find_used_bounds(raw_rows)
    if bounds is None:
        raise ExcelImportError("empty_sheet", "选中的 sheet 没有可导入数据")

    min_row, max_row, min_col, max_col = _apply_manual_bounds(
        bounds,
        raw_rows,
        start_row=start_row,
        end_row=end_row,
        start_col=start_col,
        end_col=end_col,
    )
    resolved_skip_rows = _normalize_skip_rows(skip_rows)
    if resolved_skip_rows:
        min_row += resolved_skip_rows
        if min_row > max_row:
            raise ExcelImportError(
                "invalid_skip_rows",
                "跳过行数超过当前导入范围",
                detail={"skipRows": resolved_skip_rows, "maxRowsInRange": max_row + 1},
            )
    if header_row is not None:
        header_index = header_row - 1
        if header_index < min_row or header_index > max_row:
            raise ExcelImportError(
                "invalid_header_row",
                "指定的表头行不在可导入数据范围内",
                detail={"headerRow": header_row},
            )
    else:
        header_index = _detect_header_index(raw_rows, min_row, max_row, min_col, max_col)

    data_start_index = header_index + 1
    column_count = max_col - min_col + 1
    row_count = max(0, max_row - data_start_index + 1)
    if column_count > MAX_EXCEL_IMPORT_COLUMNS:
        raise ExcelImportError(
            "too_many_columns",
            "Excel 列数超过 MVP 限制",
            detail={"maxColumns": MAX_EXCEL_IMPORT_COLUMNS, "actualColumns": column_count},
        )
    if row_count > MAX_EXCEL_IMPORT_ROWS:
        raise ExcelImportError(
            "too_many_rows",
            "Excel 行数超过 MVP 限制",
            detail={"maxRows": MAX_EXCEL_IMPORT_ROWS, "actualRows": row_count},
    )

    header_values = _slice_row_range(raw_rows[header_index], min_col, max_col)
    used_keys: set[str] = set()
    column_keys: list[str] = []
    data_rows = [
        _slice_row_range(row, min_col, max_col)
        for row in raw_rows[data_start_index : max_row + 1]
    ]
    columns: list[dict[str, Any]] = []
    column_order: list[str] = []
    for index, header_value in enumerate(header_values):
        title = _column_title(header_value, index)
        key = _column_key(title, index, used_keys)
        column_id = f"col_{index + 1:03d}"
        values = [row[index] if index < len(row) else None for row in data_rows]
        column: dict[str, Any] = {
            "id": column_id,
            "key": key,
            "title": title,
            "type": (
                column_type_overrides[index]
                if column_type_overrides and index < len(column_type_overrides)
                else _infer_column_type(values)
            ),
        }
        column_format = _column_format_for_import(
            original_col_index=min_col + index,
            data_start_index=data_start_index,
            max_row=max_row,
            style_info=style_info,
        )
        if column_format:
            column["format"] = column_format
        columns.append(column)
        column_keys.append(key)
        column_order.append(column_id)

    rows: list[dict[str, Any]] = []
    conversion_failures: list[dict[str, Any]] = []
    for row_index, values in enumerate(data_rows):
        cells: dict[str, Any] = {}
        for col_index, key in enumerate(column_keys):
            value = values[col_index] if col_index < len(values) else None
            if not _is_empty(value):
                column = columns[col_index]
                if column_type_overrides and col_index < len(column_type_overrides):
                    normalized_value, converted = _coerce_value_for_column_type(value, column["type"])
                    cells[key] = _normalize_scalar(normalized_value)
                    if not converted:
                        conversion_failures.append(
                            {
                                "cell": f"{get_column_letter(min_col + col_index + 1)}{data_start_index + row_index + 1}",
                                "column": key,
                                "type": column["type"],
                            }
                        )
                else:
                    cells[key] = _normalize_scalar(value)
        row: dict[str, Any] = {"id": f"row_{row_index + 1:03d}", "cells": cells}
        row_format = _row_format_for_import(
            original_row_index=data_start_index + row_index,
            style_info=style_info,
        )
        if row_format:
            row["format"] = row_format
        rows.append(row)
    if conversion_failures:
        warnings.append(
            _warning(
                "column_type_conversion_failed",
                "部分单元格无法按手动列类型转换，已保留原始值",
                count=len(conversion_failures),
                cells=conversion_failures[:20],
                summary=_conversion_failure_summary(conversion_failures),
            )
        )

    imported_hyperlinks: list[dict[str, Any]] = []
    for hyperlink in style_info.get("hyperlinks", []) or []:
        excel_row = int(hyperlink.get("row") or 0)
        excel_col = int(hyperlink.get("col") or 0)
        if excel_row < data_start_index + 1 or excel_row > max_row + 1:
            continue
        if excel_col < min_col + 1 or excel_col > max_col + 1:
            continue
        column_offset = excel_col - min_col - 1
        row_offset = excel_row - data_start_index - 1
        if column_offset < 0 or column_offset >= len(column_keys) or row_offset < 0 or row_offset >= len(rows):
            continue
        imported_link = {
            "cell": hyperlink.get("cell"),
            "rowId": rows[row_offset]["id"],
            "columnKey": column_keys[column_offset],
            "target": hyperlink.get("target", ""),
        }
        for key in ("targetKind", "safeToOpen", "unsupportedReason"):
            if key in hyperlink:
                imported_link[key] = hyperlink[key]
        if hyperlink.get("location"):
            imported_link["location"] = hyperlink["location"]
            parsed_location = _parse_hyperlink_location(str(hyperlink["location"]), selected_sheet_name)
            if parsed_location:
                internal_target = dict(parsed_location)
                if internal_target["isCurrentSheet"]:
                    target_row = int(internal_target["row"])
                    target_col = int(internal_target["col"])
                    target_column_offset = target_col - min_col - 1
                    target_row_offset = target_row - data_start_index - 1
                    if (
                        0 <= target_column_offset < len(column_keys)
                        and 0 <= target_row_offset < len(rows)
                    ):
                        internal_target["rowId"] = rows[target_row_offset]["id"]
                        internal_target["columnKey"] = column_keys[target_column_offset]
                else:
                    imported_link["targetKind"] = "internalCrossSheet"
                    imported_link["safeToOpen"] = False
                    imported_link["unsupportedReason"] = "cross_sheet_internal_link"
                imported_link["internalTarget"] = internal_target
        if hyperlink.get("tooltip"):
            imported_link["tooltip"] = hyperlink["tooltip"]
        imported_hyperlinks.append(imported_link)

    imported_comments: list[dict[str, Any]] = []
    for comment in style_info.get("comments", []) or []:
        excel_row = int(comment.get("row") or 0)
        excel_col = int(comment.get("col") or 0)
        if excel_row < data_start_index + 1 or excel_row > max_row + 1:
            continue
        if excel_col < min_col + 1 or excel_col > max_col + 1:
            continue
        column_offset = excel_col - min_col - 1
        row_offset = excel_row - data_start_index - 1
        if column_offset < 0 or column_offset >= len(column_keys) or row_offset < 0 or row_offset >= len(rows):
            continue
        imported_comment = {
            "cell": comment.get("cell"),
            "rowId": rows[row_offset]["id"],
            "columnKey": column_keys[column_offset],
            "text": comment.get("text", ""),
        }
        if comment.get("author"):
            imported_comment["author"] = comment["author"]
        imported_comments.append(imported_comment)

    imported_images: list[dict[str, Any]] = []
    for image in style_info.get("images", []) or []:
        excel_row = int(image.get("startRow") or 0)
        excel_col = int(image.get("startCol") or 0)
        imported_image = {
            "id": image.get("id"),
            "ref": image.get("ref"),
            "startRow": image.get("startRow"),
            "startCol": image.get("startCol"),
            "widthPx": image.get("widthPx"),
            "heightPx": image.get("heightPx"),
        }
        if image.get("endRow"):
            imported_image["endRow"] = image["endRow"]
        if image.get("endCol"):
            imported_image["endCol"] = image["endCol"]
        if image.get("format"):
            imported_image["format"] = image["format"]
        if image.get("path"):
            imported_image["path"] = image["path"]
        for key in ("mimeType", "binarySize", "thumbnailDataUrl"):
            if image.get(key) is not None:
                imported_image[key] = image[key]
        if data_start_index + 1 <= excel_row <= max_row + 1 and min_col + 1 <= excel_col <= max_col + 1:
            column_offset = excel_col - min_col - 1
            row_offset = excel_row - data_start_index - 1
            if 0 <= column_offset < len(column_keys) and 0 <= row_offset < len(rows):
                imported_image["rowId"] = rows[row_offset]["id"]
                imported_image["columnKey"] = column_keys[column_offset]
        imported_images.append(imported_image)

    imported_charts: list[dict[str, Any]] = []
    for chart in style_info.get("charts", []) or []:
        excel_row = int(chart.get("startRow") or 0)
        excel_col = int(chart.get("startCol") or 0)
        imported_chart = {
            "id": chart.get("id"),
            "ref": chart.get("ref"),
            "startRow": chart.get("startRow"),
            "startCol": chart.get("startCol"),
            "chartType": chart.get("chartType"),
            "seriesCount": chart.get("seriesCount", 0),
        }
        for key in ("endRow", "endCol", "title", "style", "widthCm", "heightCm"):
            if chart.get(key) is not None:
                imported_chart[key] = chart[key]
        if data_start_index + 1 <= excel_row <= max_row + 1 and min_col + 1 <= excel_col <= max_col + 1:
            column_offset = excel_col - min_col - 1
            row_offset = excel_row - data_start_index - 1
            if 0 <= column_offset < len(column_keys) and 0 <= row_offset < len(rows):
                imported_chart["rowId"] = rows[row_offset]["id"]
                imported_chart["columnKey"] = column_keys[column_offset]
        imported_charts.append(imported_chart)

    imported_pivot_tables: list[dict[str, Any]] = []
    for pivot_table in style_info.get("pivotTables", []) or []:
        excel_row = int(pivot_table.get("startRow") or 0)
        excel_col = int(pivot_table.get("startCol") or 0)
        imported_pivot_table = dict(pivot_table)
        if data_start_index + 1 <= excel_row <= max_row + 1 and min_col + 1 <= excel_col <= max_col + 1:
            column_offset = excel_col - min_col - 1
            row_offset = excel_row - data_start_index - 1
            if 0 <= column_offset < len(column_keys) and 0 <= row_offset < len(rows):
                imported_pivot_table["rowId"] = rows[row_offset]["id"]
                imported_pivot_table["columnKey"] = column_keys[column_offset]
        imported_pivot_tables.append(imported_pivot_table)

    source_name = Path(filename).stem or selected_sheet_name
    resolved_table_name = (table_name or source_name or selected_sheet_name).strip()
    title_detection = detect_excel_title_candidates(
        raw_rows,
        style_info,
        min_row=min_row,
        header_index=header_index,
        min_col=min_col,
        max_col=max_col,
    )
    freeze_pane = style_info.get("freezePane")
    import_range = {
        "startRow": min_row + 1,
        "endRow": max_row + 1,
        "startCol": min_col + 1,
        "endCol": max_col + 1,
    }
    data_range = {
        "startRow": data_start_index + 1,
        "endRow": max_row + 1,
        "startCol": min_col + 1,
        "endCol": max_col + 1,
    }
    excel_meta = {
        "sheetName": selected_sheet_name,
        "importRange": import_range,
        "dataRange": data_range,
        "skipRows": resolved_skip_rows,
        "mergeCellStrategy": merge_cell_strategy,
        "titleDetection": title_detection,
    }
    if freeze_pane:
        excel_meta["freezePane"] = freeze_pane
    auto_filter = style_info.get("autoFilter")
    if auto_filter:
        excel_meta["autoFilter"] = auto_filter
    merged_cells = style_info.get("mergedCells")
    if merged_cells:
        excel_meta["mergedCells"] = merged_cells
    if imported_hyperlinks:
        excel_meta["hyperlinks"] = imported_hyperlinks
    if imported_comments:
        excel_meta["comments"] = imported_comments
    if imported_images:
        excel_meta["images"] = imported_images
    if imported_charts:
        excel_meta["charts"] = imported_charts
    if imported_pivot_tables:
        excel_meta["pivotTables"] = imported_pivot_tables
    data_validations = style_info.get("dataValidations")
    if data_validations:
        excel_meta["dataValidations"] = data_validations
    table = {
        "meta": {
            "version": "tablespec.v2",
            "name": resolved_table_name,
            "description": f"Imported from Excel sheet {selected_sheet_name}",
            "locale": "zh-CN",
            "excel": excel_meta,
        },
        "columns": columns,
        "columnOrder": column_order,
        "rows": rows,
        "summaries": [],
        "view": {
            "excel": excel_meta,
        },
        "version": 1,
    }
    import_info = {
        "filename": filename,
        "sheetName": selected_sheet_name,
        "sheets": sheet_names,
        "headerRow": header_index + 1,
        "importRange": import_range,
        "dataRange": data_range,
        "skipRows": resolved_skip_rows,
        "rows": len(rows),
        "columns": len(columns),
        "titleCandidates": title_detection["titleCandidates"],
        "suggestedTableName": title_detection["suggestedTableName"],
        "titleConfidence": title_detection["confidence"],
        "view": table["view"],
        "warnings": warnings,
        "warningSummary": _warning_summary(warnings),
    }
    import_info["diagnostics"] = _excel_import_diagnostics(
        filename=filename,
        file_size_bytes=len(content),
        sheet_name=selected_sheet_name,
        sheets=sheet_names,
        rows=import_info["rows"],
        columns=import_info["columns"],
        warnings=warnings,
    )
    return table, import_info

def build_excel_import_preview(
    content: bytes,
    *,
    table_builder: Any,
    filename: str = "import.xlsx",
    table_name: str | None = None,
    sheet_name: str | None = None,
    header_row: int | None = None,
    start_row: int | None = None,
    end_row: int | None = None,
    start_col: int | None = None,
    end_col: int | None = None,
    skip_rows: int | None = None,
    sample_limit: int = 10,
    merge_cell_strategy: str = DEFAULT_EXCEL_IMPORT_MERGE_CELL_STRATEGY,
) -> dict[str, Any]:
    table, import_info = table_builder(
        content,
        filename=filename,
        table_name=table_name,
        sheet_name=sheet_name,
        header_row=header_row,
        start_row=start_row,
        end_row=end_row,
        start_col=start_col,
        end_col=end_col,
        skip_rows=skip_rows,
        merge_cell_strategy=merge_cell_strategy,
    )
    sample_rows = table.get("rows", [])[: max(0, min(sample_limit, 50))]
    sheet_summaries: list[dict[str, Any]] = []
    for candidate_sheet_name in import_info["sheets"]:
        if candidate_sheet_name == import_info["sheetName"]:
            sheet_summaries.append(
                {
                    "sheetName": candidate_sheet_name,
                    "status": "ok",
                    "headerRow": import_info["headerRow"],
                    "importRange": import_info["importRange"],
                    "dataRange": import_info["dataRange"],
                    "skipRows": import_info["skipRows"],
                    "rows": import_info["rows"],
                    "columns": import_info["columns"],
                    "warningSummary": import_info["warningSummary"],
                    **(
                        {
                            "titleCandidates": import_info.get("titleCandidates", []),
                            "suggestedTableName": import_info.get("suggestedTableName"),
                            "titleConfidence": import_info.get("titleConfidence", "none"),
                        }
                        if import_info.get("titleCandidates")
                        else {}
                    ),
                    "diagnostics": import_info["diagnostics"],
                }
            )
            continue
        try:
            _, sheet_import_info = table_builder(
                content,
                filename=filename,
                table_name=table_name,
                sheet_name=candidate_sheet_name,
                header_row=header_row,
                start_row=start_row,
                end_row=end_row,
                start_col=start_col,
                end_col=end_col,
                skip_rows=skip_rows,
                merge_cell_strategy=merge_cell_strategy,
            )
        except ExcelImportError as exc:
            sheet_summaries.append(
                {
                    "sheetName": candidate_sheet_name,
                    "status": "error",
                    "reason": exc.reason,
                    "message": exc.message,
                    "detail": exc.detail,
                }
            )
            continue
        except Exception as exc:  # noqa: BLE001
            sheet_summaries.append(
                {
                    "sheetName": candidate_sheet_name,
                    "status": "error",
                    "reason": "invalid_excel_file",
                    "message": "Excel 文件解析失败",
                    "detail": {"error": str(exc)},
                }
            )
            continue
        sheet_summaries.append(
            {
                "sheetName": candidate_sheet_name,
                "status": "ok",
                "headerRow": sheet_import_info["headerRow"],
                "importRange": sheet_import_info["importRange"],
                "dataRange": sheet_import_info["dataRange"],
                "skipRows": sheet_import_info["skipRows"],
                "rows": sheet_import_info["rows"],
                "columns": sheet_import_info["columns"],
                "warningSummary": sheet_import_info["warningSummary"],
                **(
                    {
                        "titleCandidates": sheet_import_info.get("titleCandidates", []),
                        "suggestedTableName": sheet_import_info.get("suggestedTableName"),
                        "titleConfidence": sheet_import_info.get("titleConfidence", "none"),
                    }
                    if sheet_import_info.get("titleCandidates")
                    else {}
                ),
                "diagnostics": sheet_import_info["diagnostics"],
            }
        )
    return {
        "filename": import_info["filename"],
        "tableName": table.get("meta", {}).get("name") or "",
        "sheetName": import_info["sheetName"],
        "sheets": import_info["sheets"],
        "sheetSummaries": sheet_summaries,
        "headerRow": import_info["headerRow"],
        "importRange": import_info["importRange"],
        "dataRange": import_info["dataRange"],
        "skipRows": import_info["skipRows"],
        "rows": import_info["rows"],
        "columns": import_info["columns"],
        **(
            {
                "titleCandidates": import_info.get("titleCandidates", []),
                "suggestedTableName": import_info.get("suggestedTableName"),
                "titleConfidence": import_info.get("titleConfidence", "none"),
            }
            if import_info.get("titleCandidates")
            else {}
        ),
        "view": import_info["view"],
        "columnDefs": table.get("columns", []),
        "sampleRows": sample_rows,
        "warnings": import_info["warnings"],
        "warningSummary": import_info["warningSummary"],
        "diagnostics": import_info["diagnostics"],
    }
