from __future__ import annotations

import json
from typing import Any

from app.capabilities.results import TableCommandResultV2
from app.services.excel_import_contracts_v2 import ExcelImportError
from app.services.excel_import_diagnostics_v2 import (
    batch_sheet_failure_summary as _batch_sheet_failure_summary,
    excel_import_diagnostics as _excel_import_diagnostics,
    warning as _warning,
    warning_summary as _warning_summary,
)
from app.services.excel_import_validation_v2 import (
    normalize_sheet_names as _normalize_sheet_names,
    parse_column_type_overrides as _parse_column_type_overrides,
    parse_merge_cell_strategy as _parse_merge_cell_strategy,
    parse_sheet_import_options as _parse_sheet_import_options,
    sheet_int_option as _sheet_int_option,
)


def import_excel_workbook_v2(
    *,
    file_validator: Any,
    visible_sheet_names_resolver: Any,
    table_builder: Any,
    table_bootstrapper: Any,
    excel_error_result_factory: Any,
    invalid_error_result_factory: Any,
    content: bytes,
    filename: str,
    actor_user_id: str,
    workspace_id: str | None = None,
    table_name: str | None = None,
    sheet_names: list[str] | None = None,
    header_row: int | None = None,
    start_row: int | None = None,
    end_row: int | None = None,
    start_col: int | None = None,
    end_col: int | None = None,
    skip_rows: int | None = None,
    column_types: str | None = None,
    merge_cell_strategy: str | None = None,
    sheet_options: str | None = None,
    batch_publisher=None,
) -> TableCommandResultV2:
    try:
        file_validator(content, filename)
        column_type_overrides = _parse_column_type_overrides(column_types)
        resolved_merge_cell_strategy = _parse_merge_cell_strategy(merge_cell_strategy)
        parsed_sheet_options = _parse_sheet_import_options(sheet_options)
        visible_sheet_names = visible_sheet_names_resolver(content)
        if not visible_sheet_names:
            raise ExcelImportError("empty_workbook", "Excel 文件没有可见 sheet")

        selected_sheet_names = _normalize_sheet_names(sheet_names) or visible_sheet_names
        missing_sheets = [name for name in selected_sheet_names if name not in visible_sheet_names]
        if missing_sheets:
            raise ExcelImportError(
                "sheet_not_found",
                "部分 sheet 不存在或不可见",
                detail={"missingSheets": missing_sheets, "sheets": visible_sheet_names},
            )

        parsed_tables: list[tuple[dict[str, Any], dict[str, Any]]] = []
        failed_sheets: list[dict[str, Any]] = []
        use_sheet_suffix = len(selected_sheet_names) > 1
        for sheet_name in selected_sheet_names:
            current_sheet_options = parsed_sheet_options.get(sheet_name, {})
            resolved_table_name = table_name
            if table_name and use_sheet_suffix:
                resolved_table_name = f"{table_name} - {sheet_name}"
            if str(current_sheet_options.get("tableName") or "").strip():
                resolved_table_name = str(current_sheet_options["tableName"]).strip()
            try:
                current_column_type_overrides = column_type_overrides
                if "columnTypes" in current_sheet_options and current_sheet_options.get("columnTypes") not in (None, ""):
                    current_column_type_overrides = _parse_column_type_overrides(
                        json.dumps(current_sheet_options.get("columnTypes"))
                    )
                current_merge_cell_strategy = resolved_merge_cell_strategy
                if "mergeCellStrategy" in current_sheet_options and current_sheet_options.get("mergeCellStrategy") not in (
                    None,
                    "",
                ):
                    current_merge_cell_strategy = _parse_merge_cell_strategy(
                        str(current_sheet_options.get("mergeCellStrategy") or "")
                    )
                table, import_info = table_builder(
                    content,
                    filename=filename,
                    table_name=resolved_table_name,
                    sheet_name=sheet_name,
                    header_row=_sheet_int_option(current_sheet_options, "headerRow", header_row),
                    start_row=_sheet_int_option(current_sheet_options, "startRow", start_row),
                    end_row=_sheet_int_option(current_sheet_options, "endRow", end_row),
                    start_col=_sheet_int_option(current_sheet_options, "startCol", start_col),
                    end_col=_sheet_int_option(current_sheet_options, "endCol", end_col),
                    skip_rows=_sheet_int_option(current_sheet_options, "skipRows", skip_rows),
                    column_type_overrides=current_column_type_overrides,
                    merge_cell_strategy=current_merge_cell_strategy,
                )
            except ExcelImportError as exc:
                failed_sheets.append(
                    {
                        "sheetName": sheet_name,
                        "reason": exc.reason,
                        "message": exc.message,
                        "detail": exc.detail,
                    }
                )
                continue
            parsed_tables.append((table, import_info))
        if failed_sheets and batch_publisher:
            raise ExcelImportError("incomplete_workbook", "工作簿包含无法导入的工作表，未创建任何表。",
                                   detail={"failedSheets": failed_sheets})
        if not parsed_tables:
            raise ExcelImportError(
                "all_sheets_failed",
                "所有 sheet 都导入失败",
                detail={
                    "failedSheets": failed_sheets,
                    "summary": _batch_sheet_failure_summary(
                        failed_sheets,
                        selected_sheet_count=len(selected_sheet_names),
                        imported_sheet_count=0,
                    ),
                },
            )
    except ExcelImportError as exc:
        return excel_error_result_factory(exc)
    except Exception as exc:  # noqa: BLE001
        return invalid_error_result_factory(exc)

    imported_tables: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    resolved_workspace_id: str | None = None
    staged = batch_publisher(parsed_tables) if batch_publisher else None
    for index, (table, import_info) in enumerate(parsed_tables):
        result = staged[index] if staged else table_bootstrapper(
            table=table,
            owner_user_id=actor_user_id,
            workspace_id=workspace_id,
        )
        if not result.ok:
            return result
        resolved_workspace_id = result.workspace_id or resolved_workspace_id
        warnings.extend(import_info["warnings"])
        imported_tables.append(
            {
                "tableId": result.table_id,
                "workspaceId": result.workspace_id,
                "tableName": table.get("meta", {}).get("name"),
                "sheetName": import_info["sheetName"],
                "rows": import_info["rows"],
                "columns": import_info["columns"],
                "table": result.table,
                "currentVersion": result.current_version,
                "importInfo": import_info,
            }
        )

    if failed_sheets:
        warnings.append(
            _warning(
                "batch_sheet_import_failed",
                "部分 sheet 导入失败，已导入其它可用 sheet",
                count=len(failed_sheets),
                sheets=failed_sheets[:20],
                summary=_batch_sheet_failure_summary(
                    failed_sheets,
                    selected_sheet_count=len(selected_sheet_names),
                    imported_sheet_count=len(imported_tables),
                ),
            )
        )
    diagnostics = _excel_import_diagnostics(
        filename=filename,
        file_size_bytes=len(content),
        sheets=selected_sheet_names,
        warnings=warnings,
        imported_sheet_count=len(imported_tables),
        failed_sheets=failed_sheets,
    )

    return TableCommandResultV2(
        ok=True,
        type="tables",
        content="Excel 工作簿批量导入部分成功" if failed_sheets else "Excel 工作簿批量导入成功",
        workspace_id=resolved_workspace_id,
        extra={
            "importedTables": imported_tables,
            "tableIds": [item["tableId"] for item in imported_tables],
            "failedSheets": failed_sheets,
            "warnings": warnings,
            "warningSummary": _warning_summary(warnings),
            "diagnostics": diagnostics,
        },
    )
