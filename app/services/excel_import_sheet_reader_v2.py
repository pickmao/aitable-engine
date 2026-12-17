from __future__ import annotations

from io import BytesIO
from typing import Any

from openpyxl import load_workbook
from openpyxl.cell.cell import Cell
from openpyxl.utils.cell import column_index_from_string

from app.services.excel_import_contracts_v2 import ExcelImportError
from app.services.excel_import_diagnostics_v2 import (
    formula_cell_warning_summary as _formula_cell_warning_summary,
    formula_uses_dynamic_array_feature as _formula_uses_dynamic_array_feature,
    formula_warning_summary as _formula_warning_summary,
    multiple_sheets_summary as _multiple_sheets_summary,
    warning as _warning,
)
from app.services.excel_import_validation_v2 import (
    DEFAULT_EXCEL_IMPORT_MERGE_CELL_STRATEGY,
)
from app.services.excel_named_ranges_v2 import workbook_named_ranges as _workbook_named_ranges
from app.services.excel_import_data_validation_v2 import (
    data_validation_infos as _data_validation_infos,
    data_validation_summary as _data_validation_summary,
)
from app.services.excel_import_hyperlinks_v2 import (
    hyperlink_infos as _hyperlink_infos,
    hyperlink_summary as _hyperlink_summary,
)
from app.services.excel_import_formatting_v2 import (
    DEFAULT_EXCEL_COLUMN_WIDTH,
    auto_filter_info as _auto_filter_info,
    auto_filter_warning_summary as _auto_filter_warning_summary,
    excel_border as _excel_border,
    excel_color_to_css as _excel_color_to_css,
    excel_fill_color_to_css as _excel_fill_color_to_css,
    excel_fill_pattern as _excel_fill_pattern,
    excel_font_family as _excel_font_family,
    excel_font_size_pt as _excel_font_size_pt,
    freeze_pane_info as _freeze_pane_info,
    merged_cell_infos as _merged_cell_infos,
    merged_cell_summary as _merged_cell_summary,
    workbook_theme_colors as _workbook_theme_colors,
)
from app.services.excel_import_media_v2 import (
    chart_infos as _chart_infos,
    chart_summary as _chart_summary,
    comment_infos as _comment_infos,
    comment_summary as _comment_summary,
    image_infos as _image_infos,
    image_summary as _image_summary,
    pivot_table_infos as _pivot_table_infos,
    pivot_table_summary as _pivot_table_summary,
)


def load_sheet_values(
    content: bytes,
    *,
    formula_evaluator: Any,
    formula_hyperlink_resolver: Any,
    sheet_name: str | None,
    merge_cell_strategy: str = DEFAULT_EXCEL_IMPORT_MERGE_CELL_STRATEGY,
) -> tuple[str, list[str], list[list[Any]], dict[str, Any], list[dict[str, Any]]]:
    formula_workbook = load_workbook(BytesIO(content), read_only=False, data_only=False)
    data_workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    warnings: list[dict[str, Any]] = []

    visible_sheet_names = [
        sheet.title
        for sheet in formula_workbook.worksheets
        if getattr(sheet, "sheet_state", "visible") == "visible"
    ]
    if not visible_sheet_names:
        raise ExcelImportError("empty_workbook", "Excel 文件没有可见 sheet")
    if len(visible_sheet_names) > 1 and not sheet_name:
        warnings.append(
            _warning(
                "multiple_sheets",
                "检测到多个 sheet，已默认导入第一个可见 sheet",
                sheets=visible_sheet_names,
                summary=_multiple_sheets_summary(visible_sheet_names, visible_sheet_names[0]),
            )
        )

    selected_sheet_name = sheet_name or visible_sheet_names[0]
    if selected_sheet_name not in formula_workbook.sheetnames:
        raise ExcelImportError(
            "sheet_not_found",
            f"未找到 sheet: {selected_sheet_name}",
            detail={"sheets": formula_workbook.sheetnames},
        )

    formula_sheet = formula_workbook[selected_sheet_name]
    data_rows_by_sheet = {
        worksheet.title: [list(row) for row in worksheet.iter_rows(values_only=True)]
        for worksheet in data_workbook.worksheets
    }
    named_ranges = _workbook_named_ranges(formula_workbook, content)
    data_rows = data_rows_by_sheet[selected_sheet_name]

    merged_ranges = list(formula_sheet.merged_cells.ranges)
    if merged_ranges:
        merged_summary = _merged_cell_summary(merged_ranges)
        if merge_cell_strategy == "reject":
            raise ExcelImportError(
                "merged_cells_rejected",
                "检测到合并单元格，当前导入策略要求取消导入",
                detail={"count": len(merged_ranges), "summary": merged_summary},
            )
        warnings.append(
            _warning(
                "merged_cells",
                "检测到合并单元格，已按选择的策略导入",
                count=len(merged_ranges),
                strategy=merge_cell_strategy,
                summary=merged_summary,
            )
        )

    auto_filter_info = _auto_filter_info(formula_sheet.auto_filter)
    if auto_filter_info and (
        auto_filter_info.get("filterColumnCount") or auto_filter_info.get("sortConditionCount")
    ):
        warnings.append(
            _warning(
                "excel_auto_filter_conditions_ignored",
                "检测到 Excel 原生筛选或排序条件，当前仅保留筛选范围，未复刻原生条件",
                filterColumnCount=auto_filter_info.get("filterColumnCount", 0),
                sortConditionCount=auto_filter_info.get("sortConditionCount", 0),
                summary=_auto_filter_warning_summary(auto_filter_info),
            )
        )

    formula_rows = [list(row) for row in formula_sheet.iter_rows()]
    formula_cells = [
        cell
        for row in formula_rows
        for cell in row
        if isinstance(cell, Cell) and cell.data_type == "f"
    ]
    formulas = [cell.coordinate for cell in formula_cells]
    external_formula_cells = [
        {"cell": cell.coordinate, "formula": str(cell.value)[:120]}
        for cell in formula_cells
        if "[" in str(cell.value) and "]" in str(cell.value)
    ]
    if external_formula_cells:
        warnings.append(
            _warning(
                "external_workbook_formulas_ignored",
                "检测到外部工作簿引用，当前不会读取外部文件，相关公式无法计算时保留文本",
                count=len(external_formula_cells),
                cells=external_formula_cells[:20],
                summary=_formula_cell_warning_summary(external_formula_cells),
            )
        )
    dynamic_array_formula_cells = [
        {"cell": cell.coordinate, "formula": str(cell.value)[:120]}
        for cell in formula_cells
        if _formula_uses_dynamic_array_feature(cell.value)
    ]
    if dynamic_array_formula_cells:
        warnings.append(
            _warning(
                "dynamic_array_formulas_ignored",
                "检测到动态数组或溢出公式，当前不会展开溢出区域，无法计算时保留公式文本",
                count=len(dynamic_array_formula_cells),
                cells=dynamic_array_formula_cells[:20],
                summary=_formula_cell_warning_summary(dynamic_array_formula_cells),
            )
        )
    comments = _comment_infos(formula_rows)
    if comments:
        warnings.append(
            _warning(
                "comments_imported_as_metadata",
                "检测到批注，当前导入仅保留单元格值，批注未导入",
                count=len(comments),
                cells=comments[:20],
                summary=_comment_summary(comments),
            )
        )

    normal_hyperlinks = _hyperlink_infos(formula_rows, selected_sheet_name)
    formula_hyperlinks: list[dict[str, Any]] = []

    data_validations = _data_validation_infos(formula_sheet, named_ranges)
    if data_validations:
        warnings.append(
            _warning(
                "data_validations_imported_as_metadata",
                "检测到数据验证或下拉规则，当前导入暂不复刻单元格输入限制",
                count=len(data_validations),
                validations=data_validations[:20],
                summary=_data_validation_summary(data_validations),
            )
        )

    images = _image_infos(list(getattr(formula_sheet, "_images", []) or []))
    if images:
        warnings.append(
            _warning(
                "images_imported_as_metadata",
                "检测到图片，当前导入暂不保留图片对象",
                count=len(images),
                images=images[:20],
                summary=_image_summary(images),
            )
        )

    charts = _chart_infos(list(getattr(formula_sheet, "_charts", []) or []))
    if charts:
        warnings.append(
            _warning(
                "charts_imported_as_metadata",
                "检测到图表，当前导入暂不保留图表对象",
                count=len(charts),
                charts=charts[:20],
                summary=_chart_summary(charts),
            )
        )

    pivot_tables = _pivot_table_infos(list(getattr(formula_sheet, "_pivots", []) or []))
    if pivot_tables:
        warnings.append(
            _warning(
                "pivot_tables_imported_as_metadata",
                "检测到数据透视表，当前导入暂不保留数据透视表对象",
                count=len(pivot_tables),
                pivotTables=pivot_tables[:20],
                summary=_pivot_table_summary(pivot_tables),
            )
        )

    theme_colors = _workbook_theme_colors(formula_workbook)
    number_format_rows = [
        [cell.number_format for cell in row]
        for row in formula_rows
    ]
    horizontal_alignment_rows = [
        [cell.alignment.horizontal for cell in row]
        for row in formula_rows
    ]
    vertical_alignment_rows = [
        [cell.alignment.vertical for cell in row]
        for row in formula_rows
    ]
    wrap_text_rows = [
        [True if cell.alignment.wrap_text else None for cell in row]
        for row in formula_rows
    ]
    font_color_rows = [
        [_excel_color_to_css(cell.font.color, theme_colors) for cell in row]
        for row in formula_rows
    ]
    fill_color_rows = [
        [_excel_fill_color_to_css(cell, theme_colors) for cell in row]
        for row in formula_rows
    ]
    fill_pattern_rows = [
        [_excel_fill_pattern(cell, theme_colors) for cell in row]
        for row in formula_rows
    ]
    font_bold_rows = [
        [True if cell.font.bold else None for cell in row]
        for row in formula_rows
    ]
    font_italic_rows = [
        [True if cell.font.italic else None for cell in row]
        for row in formula_rows
    ]
    font_size_rows = [
        [_excel_font_size_pt(cell.font.sz) for cell in row]
        for row in formula_rows
    ]
    font_underline_rows = [
        [True if cell.font.underline else None for cell in row]
        for row in formula_rows
    ]
    font_strike_rows = [
        [True if cell.font.strike else None for cell in row]
        for row in formula_rows
    ]
    font_family_rows = [
        [_excel_font_family(cell.font.name) for cell in row]
        for row in formula_rows
    ]
    border_rows = [
        [_excel_border(cell, theme_colors) for cell in row]
        for row in formula_rows
    ]
    column_widths: dict[int, float] = {}
    hidden_columns: set[int] = set()
    for column_letter, dimension in formula_sheet.column_dimensions.items():
        col_index = column_index_from_string(column_letter) - 1
        if dimension.hidden:
            hidden_columns.add(col_index)
        if dimension.width is None or abs(dimension.width - DEFAULT_EXCEL_COLUMN_WIDTH) < 0.01:
            continue
        column_widths[col_index] = float(dimension.width)
    row_heights: dict[int, float] = {}
    hidden_rows: set[int] = set()
    for row_number, dimension in formula_sheet.row_dimensions.items():
        row_index = row_number - 1
        if dimension.hidden:
            hidden_rows.add(row_index)
        if dimension.height is None:
            continue
        row_heights[row_index] = float(dimension.height)
    formula_cache_count = 0
    formula_calculated_count = 0
    formula_fallback_count = 0
    formula_fallback_cells: list[dict[str, str]] = []

    rows: list[list[Any]] = []
    for row_index, formula_row in enumerate(formula_rows):
        row_values: list[Any] = []
        for col_index, formula_cell in enumerate(formula_row):
            covered_merged_range = next(
                (
                    merged_range
                    for merged_range in merged_ranges
                    if merged_range.min_row <= row_index + 1 <= merged_range.max_row
                    and merged_range.min_col <= col_index + 1 <= merged_range.max_col
                    and (row_index + 1, col_index + 1) != (merged_range.min_row, merged_range.min_col)
                ),
                None,
            )
            if covered_merged_range is not None:
                if merge_cell_strategy == "fill":
                    anchor_row_index = covered_merged_range.min_row - 1
                    anchor_col_index = covered_merged_range.min_col - 1
                    anchor_value = (
                        row_values[anchor_col_index]
                        if anchor_row_index == row_index and anchor_col_index < len(row_values)
                        else rows[anchor_row_index][anchor_col_index]
                        if anchor_row_index < len(rows) and anchor_col_index < len(rows[anchor_row_index])
                        else None
                    )
                    row_values.append(anchor_value)
                else:
                    row_values.append(None)
                continue

            data_value = (
                data_rows[row_index][col_index]
                if row_index < len(data_rows) and col_index < len(data_rows[row_index])
                else None
            )
            if isinstance(formula_cell, Cell) and formula_cell.data_type == "f":
                formula_hyperlink = formula_hyperlink_resolver(
                    formula_cell,
                    evaluated_rows=rows,
                    current_row_values=row_values,
                    data_rows=data_rows,
                    current_sheet_name=selected_sheet_name,
                    workbook_data_rows=data_rows_by_sheet,
                    named_ranges=named_ranges,
                )
                if formula_hyperlink is not None:
                    formula_hyperlinks.append(formula_hyperlink)
            if data_value is None and isinstance(formula_cell, Cell) and formula_cell.data_type == "f":
                evaluated_formula = (
                    None
                    if _formula_uses_dynamic_array_feature(formula_cell.value)
                    else formula_evaluator(
                        formula_cell.value,
                        evaluated_rows=rows,
                        current_row_values=row_values,
                        data_rows=data_rows,
                        current_row_number=row_index + 1,
                        current_column_number=col_index + 1,
                        current_sheet_name=selected_sheet_name,
                        workbook_data_rows=data_rows_by_sheet,
                        named_ranges=named_ranges,
                    )
                )
                if evaluated_formula is None:
                    formula_fallback_count += 1
                    formula_fallback_cells.append(
                        {"cell": formula_cell.coordinate, "formula": str(formula_cell.value)[:120]}
                    )
                    row_values.append(formula_cell.value)
                else:
                    formula_calculated_count += 1
                    row_values.append(evaluated_formula)
            else:
                if data_value is not None and isinstance(formula_cell, Cell) and formula_cell.data_type == "f":
                    formula_cache_count += 1
                row_values.append(data_value)
        rows.append(row_values)

    if formulas:
        warnings.append(
            _warning(
                "formulas_static_values",
                "检测到公式，已优先导入缓存值；无缓存值时会尝试计算常见公式，无法计算的公式保留文本",
                count=len(formulas),
                cached=formula_cache_count,
                calculated=formula_calculated_count,
                fallback=formula_fallback_count,
                fallbackCells=formula_fallback_cells[:20],
                summary=_formula_warning_summary(
                    formula_cells,
                    cached=formula_cache_count,
                    calculated=formula_calculated_count,
                    fallback=formula_fallback_count,
                    fallback_cells=formula_fallback_cells,
                ),
            )
        )

    hyperlinks = normal_hyperlinks + formula_hyperlinks
    if hyperlinks:
        warnings.append(
            _warning(
                "hyperlinks_imported_as_metadata",
                "检测到超链接，当前导入保留单元格显示值，并将链接目标写入 Excel 元数据",
                count=len(hyperlinks),
                cells=hyperlinks[:20],
                summary=_hyperlink_summary(hyperlinks),
            )
        )

    return selected_sheet_name, visible_sheet_names, rows, {
        "columnWidths": column_widths,
        "hiddenColumns": hidden_columns,
        "freezePane": _freeze_pane_info(formula_sheet.freeze_panes),
        "autoFilter": auto_filter_info,
        "mergedCells": _merged_cell_infos(merged_ranges),
        "numberFormats": number_format_rows,
        "horizontalAlignments": horizontal_alignment_rows,
        "verticalAlignments": vertical_alignment_rows,
        "wrapText": wrap_text_rows,
        "fontColors": font_color_rows,
        "fillColors": fill_color_rows,
        "fillPatterns": fill_pattern_rows,
        "fontBold": font_bold_rows,
        "fontItalic": font_italic_rows,
        "fontSizes": font_size_rows,
        "fontUnderline": font_underline_rows,
        "fontStrike": font_strike_rows,
        "fontFamilies": font_family_rows,
        "borders": border_rows,
        "rowHeights": row_heights,
        "hiddenRows": hidden_rows,
        "hyperlinks": hyperlinks,
        "comments": comments,
        "images": images,
        "charts": charts,
        "pivotTables": pivot_tables,
        "dataValidations": data_validations,
    }, warnings
