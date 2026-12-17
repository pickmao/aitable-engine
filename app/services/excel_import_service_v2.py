from __future__ import annotations

import ast
import json
import re
from datetime import date, datetime, time, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.cell.cell import Cell
from openpyxl.utils.datetime import from_excel, to_excel
from openpyxl.utils.cell import column_index_from_string, get_column_letter, range_boundaries

from app.capabilities.results import TableCommandResultV2
from app.services.excel_import_contracts_v2 import ExcelImportError
from app.services.excel_import_diagnostics_v2 import (
    batch_sheet_failure_summary as _batch_sheet_failure_summary,
    excel_import_diagnostics as _excel_import_diagnostics,
    formula_cell_warning_summary as _formula_cell_warning_summary,
    formula_text_outside_strings as _formula_text_outside_strings,
    formula_uses_dynamic_array_feature as _formula_uses_dynamic_array_feature,
    formula_warning_summary as _formula_warning_summary,
    multiple_sheets_summary as _multiple_sheets_summary,
    warning as _warning,
    warning_summary as _warning_summary,
)
from app.services.excel_import_limits_v2 import (
    MAX_EXCEL_IMPORT_COLUMNS,
    MAX_EXCEL_IMPORT_ROWS,
)
from app.services.excel_import_sheet_reader_v2 import (
    load_sheet_values as _load_sheet_values_impl,
)
from app.services.excel_import_table_builder_v2 import (
    build_excel_import_preview as _build_excel_import_preview_impl,
    build_table_from_excel_bytes as _build_table_from_excel_bytes_impl,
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
from app.services.excel_formula_syntax_v2 import (
    split_formula_args as _split_formula_args,
)
from app.services.excel_formula_aggregate_runtime_v2 import (
    evaluate_aggregate_function_result as _evaluate_aggregate_function_result_impl,
    evaluate_aggregate_options_formula as _evaluate_aggregate_options_formula_impl,
    evaluate_conditional_aggregate_formula as _evaluate_conditional_aggregate_formula_impl,
    evaluate_multi_conditional_aggregate_formula as _evaluate_multi_conditional_aggregate_formula_impl,
    evaluate_percent_rank_formula as _evaluate_percent_rank_formula_impl,
    evaluate_rank_formula as _evaluate_rank_formula_impl,
    evaluate_standard_aggregate_formula as _evaluate_standard_aggregate_formula,
    evaluate_subtotal_formula as _evaluate_subtotal_formula_impl,
    formula_criteria_matches as _formula_criteria_matches_impl,
)
from app.services.excel_formula_arithmetic_v2 import (
    evaluate_safe_arithmetic_node as _evaluate_safe_arithmetic_node_impl,
    formula_randbetween as _formula_randbetween,
    formula_random as _formula_random,
)
from app.services.excel_formula_arguments_v2 import (
    formula_scalar_arg as _formula_scalar_arg_impl,
    formula_values_arg as _formula_values_arg_impl,
)
from app.services.excel_formula_conversions_v2 import (
    evaluate_datevalue_formula as _evaluate_datevalue_formula,
    evaluate_numbervalue_formula as _evaluate_numbervalue_formula,
    evaluate_timevalue_formula as _evaluate_timevalue_formula,
    evaluate_type_check_formula as _evaluate_type_check_formula,
    evaluate_value_formula as _evaluate_value_formula,
)
from app.services.excel_formula_control_runtime_v2 import (
    evaluate_error_fallback_formula as _evaluate_error_fallback_formula_impl,
    evaluate_formula_arg_value as _evaluate_formula_arg_value_impl,
    evaluate_multi_branch_formula as _evaluate_multi_branch_formula_impl,
    evaluate_text_concat_expression as _evaluate_text_concat_expression_impl,
    split_text_concat_parts as _split_text_concat_parts_impl,
)
from app.services.excel_formula_date_runtime_v2 import (
    evaluate_date_formula as _evaluate_date_formula,
)
from app.services.excel_formula_dispatch_runtime_v2 import (
    FormulaRuntimeDependencies,
    evaluate_excel_formula as _evaluate_excel_formula_impl,
)
from app.services.excel_formula_expression_v2 import (
    evaluate_arithmetic_formula as _evaluate_arithmetic_formula,
)
from app.services.excel_formula_numbers_v2 import (
    ceiling_math as _ceiling_math,
    floor_math as _floor_math,
    formula_nonnegative_int as _formula_nonnegative_int,
    normalize_formula_number as _normalize_formula_number,
    round_away_from_zero as _round_away_from_zero,
    round_half_away_from_zero as _round_half_away_from_zero,
    round_toward_zero as _round_toward_zero,
    to_formula_number as _to_formula_number,
)
from app.services.excel_formula_references_v2 import (
    bounds_for_formula_reference as _bounds_for_formula_reference,
    cell_value_for_formula as _cell_value_for_formula,
    external_cell_value_for_formula as _external_cell_value_for_formula,
    evaluate_reference_info_formula as _evaluate_reference_info_formula_impl,
    format_excel_address as _format_excel_address,
    formula_reference_text as _formula_reference_text,
    indirect_formula_reference as _indirect_formula_reference,
    matrix_for_formula_reference as _matrix_for_formula_reference,
    offset_formula_reference as _offset_formula_reference,
    values_for_formula_reference as _values_for_formula_reference,
)
from app.services.excel_formula_lookup_v2 import (
    lookup_equal as _formula_lookup_equal,
)
from app.services.excel_formula_lookup_runtime_v2 import (
    evaluate_hlookup_formula as _evaluate_hlookup_formula,
    evaluate_index_formula as _evaluate_index_formula,
    evaluate_linear_regression_formula as _evaluate_linear_regression_formula,
    evaluate_lookup_formula as _evaluate_lookup_formula,
    evaluate_match_formula as _evaluate_match_formula,
    evaluate_relationship_stat_formula as _evaluate_relationship_stat_formula,
    evaluate_sumproduct_formula as _evaluate_sumproduct_formula,
    evaluate_vlookup_formula as _evaluate_vlookup_formula,
    evaluate_xlookup_formula as _evaluate_xlookup_formula,
    evaluate_xmatch_formula as _evaluate_xmatch_formula,
)
from app.services.excel_formula_text_v2 import (
    evaluate_text_formula as _evaluate_text_formula,
    evaluate_text_transform_formula as _evaluate_text_transform_formula,
)
from app.services.excel_formula_values_v2 import (
    formula_text_value as _formula_text_value,
)
from app.services.excel_formula_finance_runtime_v2 import (
    evaluate_financial_formula as _evaluate_financial_formula,
)
from app.services.excel_formula_dates_v2 import (
    formula_now as _formula_now,
    formula_today as _formula_today,
    to_formula_date as _to_formula_date,
)
from app.services.excel_named_ranges_v2 import (
    FormulaNamedRanges,
    FormulaRangeRef,
    named_formula_entry as _named_formula_entry,
    named_formula_reference as _named_formula_reference,
    parse_formula_reference as _parse_formula_reference,
    workbook_named_ranges as _workbook_named_ranges,
    workbook_rows_for_sheet as _workbook_rows_for_sheet,
)
from app.services.excel_import_data_validation_v2 import (
    data_validation_infos as _data_validation_infos,
    data_validation_summary as _data_validation_summary,
)
from app.services.excel_import_hyperlinks_v2 import (
    hyperlink_infos as _hyperlink_infos,
    hyperlink_summary as _hyperlink_summary,
    hyperlink_summary_scheme as _hyperlink_summary_scheme,
    hyperlink_target_metadata as _hyperlink_target_metadata,
    parse_hyperlink_location as _parse_hyperlink_location,
)
from app.services.excel_import_formatting_v2 import (
    DEFAULT_EXCEL_COLUMN_WIDTH,
    apply_excel_tint as _apply_excel_tint,
    auto_filter_info as _auto_filter_info,
    auto_filter_warning_summary as _auto_filter_warning_summary,
    classify_excel_number_format as _classify_excel_number_format,
    column_format_for_import as _column_format_for_import,
    excel_border as _excel_border,
    excel_border_side as _excel_border_side,
    excel_color_to_css as _excel_color_to_css,
    excel_column_width_to_px as _excel_column_width_to_px,
    excel_fill_color_to_css as _excel_fill_color_to_css,
    excel_fill_pattern as _excel_fill_pattern,
    excel_font_family as _excel_font_family,
    excel_font_size_pt as _excel_font_size_pt,
    excel_font_size_to_px as _excel_font_size_to_px,
    excel_row_height_to_px as _excel_row_height_to_px,
    freeze_pane_info as _freeze_pane_info,
    is_meaningful_number_format as _is_meaningful_number_format,
    merged_cell_infos as _merged_cell_infos,
    merged_cell_summary as _merged_cell_summary,
    normalize_excel_horizontal_alignment as _normalize_excel_horizontal_alignment,
    normalize_excel_vertical_alignment as _normalize_excel_vertical_alignment,
    rgb_hex_to_css as _rgb_hex_to_css,
    row_format_for_import as _row_format_for_import,
    workbook_theme_colors as _workbook_theme_colors,
)
from app.services.excel_import_media_v2 import (
    MAX_EXCEL_IMAGE_THUMBNAIL_BYTES,
    chart_infos as _chart_infos,
    chart_summary as _chart_summary,
    chart_title_text as _chart_title_text,
    comment_infos as _comment_infos,
    comment_summary as _comment_summary,
    drawing_anchor_info as _drawing_anchor_info,
    image_binary_bytes as _image_binary_bytes,
    image_infos as _image_infos,
    image_mime_type as _image_mime_type,
    image_summary as _image_summary,
    pivot_table_infos as _pivot_table_infos,
    pivot_table_summary as _pivot_table_summary,
)
from app.services.excel_import_validation_v2 import (
    DEFAULT_EXCEL_IMPORT_MERGE_CELL_STRATEGY,
    MAX_EXCEL_IMPORT_BYTES,
    normalize_sheet_names as _normalize_sheet_names,
    normalize_skip_rows as _normalize_skip_rows,
    parse_column_type_overrides as _parse_column_type_overrides,
    parse_merge_cell_strategy as _parse_merge_cell_strategy,
    parse_sheet_import_options as _parse_sheet_import_options,
    sheet_int_option as _sheet_int_option,
    validate_excel_import_file as _validate_excel_import_file,
)
from app.services.excel_import_workbook_orchestrator_v2 import (
    import_excel_workbook_v2 as _import_excel_workbook_v2_impl,
)
from app.services.table_command_service_v2 import bootstrap_table_v2


AGGREGATE_FORMULA_PATTERN = re.compile(
    r"^(SUM|SUMSQ|AVERAGE|AVERAGEA|COUNT|COUNTA|COUNTBLANK|MIN|MINA|MAX|MAXA|PRODUCT|MEDIAN|MODE|MODE\.SNGL|AVEDEV|DEVSQ|GEOMEAN|HARMEAN|SKEW|SKEW\.P|KURT|TRIMMEAN|LARGE|SMALL|PERCENTILE\.INC|PERCENTILE\.EXC|QUARTILE\.INC|QUARTILE\.EXC|STDEV\.P|STDEV\.S|VAR\.P|VAR\.S)\((.*)\)$",
    re.IGNORECASE,
)
# Compatibility exports. Runtime callers use the dedicated audit service;
# these aliases keep older imports stable until the legacy block is removed.
from app.services.excel_import_audit_service_v2 import (  # noqa: E402,F811
    ExcelImportAuditQueryError,
    _audit_events as _excel_import_audit_events,
    list_excel_import_audit_events_v2,
    record_excel_import_audit_event_v2,
    reset_excel_import_audit_log_v2,
)


def _evaluate_safe_arithmetic_node(node: ast.AST) -> Any:
    """Adapt the pure arithmetic runtime to patchable random providers."""

    return _evaluate_safe_arithmetic_node_impl(
        node,
        random_func=_formula_random,
        randbetween_func=_formula_randbetween,
    )






def _visible_sheet_names(content: bytes) -> list[str]:
    workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    return [
        sheet.title
        for sheet in workbook.worksheets
        if getattr(sheet, "sheet_state", "visible") == "visible"
    ]






def _formula_hyperlink_info(
    cell: Cell,
    *,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_sheet_name: str,
    named_ranges: FormulaNamedRanges,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
) -> dict[str, Any] | None:
    formula = cell.value
    if not isinstance(formula, str) or not formula.startswith("="):
        return None
    match = re.match(r"^=HYPERLINK\((.*)\)$", formula.strip(), re.IGNORECASE)
    if match is None:
        return None
    args = _split_formula_args(match.group(1))
    if len(args) not in (1, 2):
        return None

    link_location = _formula_scalar_arg(
        args[0],
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=cell.row,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if link_location is None:
        return None

    target = _formula_text_value(link_location).strip()
    if not target:
        return None

    info: dict[str, Any] = {
        "cell": cell.coordinate,
        "row": cell.row,
        "col": cell.column,
        "target": target[:500],
    }
    if target.startswith("#"):
        location = target[1:].strip()
        if not location:
            return None
        info["target"] = ""
        info["location"] = location[:500]
        parsed_location = _parse_hyperlink_location(location, current_sheet_name)
        if parsed_location and not parsed_location["isCurrentSheet"]:
            info["targetKind"] = "internalCrossSheet"
            info["safeToOpen"] = False
            info["unsupportedReason"] = "cross_sheet_internal_link"
    else:
        info.update(_hyperlink_target_metadata(target))
    return info




def _formula_scalar_arg(
    arg: str,
    *,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> Any:
    return _formula_scalar_arg_impl(
        arg,
        text_concat_evaluator=_evaluate_text_concat_expression,
        formula_evaluator=_evaluate_excel_formula,
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )


def _formula_values_arg(
    arg: str,
    *,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> list[Any] | None:
    return _formula_values_arg_impl(
        arg,
        scalar_resolver=_formula_scalar_arg,
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )










def _evaluate_subtotal_formula(args_text: str, **context: Any) -> int | float | None:
    return _evaluate_subtotal_formula_impl(
        args_text,
        scalar_resolver=_formula_scalar_arg,
        values_resolver=_formula_values_arg,
        **context,
    )


def _evaluate_aggregate_function_result(
    aggregate_function: str,
    values: list[Any],
    *,
    rank_or_percentile: Any = None,
) -> int | float | None:
    return _evaluate_aggregate_function_result_impl(
        aggregate_function,
        values,
        rank_or_percentile=rank_or_percentile,
    )


def _evaluate_aggregate_options_formula(args_text: str, **context: Any) -> int | float | None:
    return _evaluate_aggregate_options_formula_impl(
        args_text,
        scalar_resolver=_formula_scalar_arg,
        values_resolver=_formula_values_arg,
        **context,
    )










def _evaluate_error_fallback_formula(args_text: str, **context: Any) -> Any:
    return _evaluate_error_fallback_formula_impl(
        args_text,
        scalar_resolver=_formula_scalar_arg,
        **context,
    )


def _split_text_concat_parts(expression: str) -> list[str] | None:
    return _split_text_concat_parts_impl(expression)


def _evaluate_text_concat_expression(expression: str, **context: Any) -> str | None:
    return _evaluate_text_concat_expression_impl(
        expression,
        argument_resolver=_evaluate_formula_arg_value,
        **context,
    )


def _evaluate_formula_arg_value(arg: str, **context: Any) -> Any:
    return _evaluate_formula_arg_value_impl(
        arg,
        scalar_resolver=_formula_scalar_arg,
        formula_resolver=_evaluate_excel_formula,
        **context,
    )


def _evaluate_multi_branch_formula(function_name: str, args_text: str, **context: Any) -> Any:
    return _evaluate_multi_branch_formula_impl(
        function_name,
        args_text,
        argument_resolver=_evaluate_formula_arg_value,
        **context,
    )


def _evaluate_rank_formula(function_name: str, args_text: str, **context: Any) -> int | float | None:
    return _evaluate_rank_formula_impl(
        function_name,
        args_text,
        scalar_resolver=_formula_scalar_arg,
        values_resolver=_formula_values_arg,
        **context,
    )


def _evaluate_percent_rank_formula(function_name: str, args_text: str, **context: Any) -> int | float | None:
    return _evaluate_percent_rank_formula_impl(
        function_name,
        args_text,
        scalar_resolver=_formula_scalar_arg,
        values_resolver=_formula_values_arg,
        **context,
    )


def _formula_criteria_matches(value: Any, criteria: Any) -> bool:
    return _formula_criteria_matches_impl(value, criteria)


def _evaluate_conditional_aggregate_formula(function_name: str, args_text: str, **context: Any) -> int | float | None:
    return _evaluate_conditional_aggregate_formula_impl(
        function_name,
        args_text,
        scalar_resolver=_formula_scalar_arg,
        values_resolver=_formula_values_arg,
        **context,
    )


def _evaluate_multi_conditional_aggregate_formula(function_name: str, args_text: str, **context: Any) -> int | float | None:
    return _evaluate_multi_conditional_aggregate_formula_impl(
        function_name,
        args_text,
        scalar_resolver=_formula_scalar_arg,
        values_resolver=_formula_values_arg,
        **context,
    )










def _evaluate_reference_info_formula(function_name: str, args_text: str, **context: Any) -> int | str | None:
    return _evaluate_reference_info_formula_impl(
        function_name,
        args_text,
        scalar_resolver=_formula_scalar_arg,
        **context,
    )


_FORMULA_RUNTIME_DEPENDENCIES = FormulaRuntimeDependencies(
    evaluate_aggregate_options_formula=_evaluate_aggregate_options_formula,
    evaluate_arithmetic_formula=_evaluate_arithmetic_formula,
    evaluate_conditional_aggregate_formula=_evaluate_conditional_aggregate_formula,
    evaluate_date_formula=_evaluate_date_formula,
    evaluate_datevalue_formula=_evaluate_datevalue_formula,
    evaluate_error_fallback_formula=_evaluate_error_fallback_formula,
    evaluate_financial_formula=_evaluate_financial_formula,
    evaluate_hlookup_formula=_evaluate_hlookup_formula,
    evaluate_index_formula=_evaluate_index_formula,
    evaluate_linear_regression_formula=_evaluate_linear_regression_formula,
    evaluate_lookup_formula=_evaluate_lookup_formula,
    evaluate_match_formula=_evaluate_match_formula,
    evaluate_multi_branch_formula=_evaluate_multi_branch_formula,
    evaluate_multi_conditional_aggregate_formula=_evaluate_multi_conditional_aggregate_formula,
    evaluate_numbervalue_formula=_evaluate_numbervalue_formula,
    evaluate_percent_rank_formula=_evaluate_percent_rank_formula,
    evaluate_rank_formula=_evaluate_rank_formula,
    evaluate_reference_info_formula=_evaluate_reference_info_formula,
    evaluate_relationship_stat_formula=_evaluate_relationship_stat_formula,
    evaluate_safe_arithmetic_node=_evaluate_safe_arithmetic_node,
    evaluate_standard_aggregate_formula=_evaluate_standard_aggregate_formula,
    evaluate_subtotal_formula=_evaluate_subtotal_formula,
    evaluate_sumproduct_formula=_evaluate_sumproduct_formula,
    evaluate_text_concat_expression=_evaluate_text_concat_expression,
    evaluate_text_formula=_evaluate_text_formula,
    evaluate_text_transform_formula=_evaluate_text_transform_formula,
    evaluate_timevalue_formula=_evaluate_timevalue_formula,
    evaluate_type_check_formula=_evaluate_type_check_formula,
    evaluate_value_formula=_evaluate_value_formula,
    evaluate_vlookup_formula=_evaluate_vlookup_formula,
    evaluate_xlookup_formula=_evaluate_xlookup_formula,
    evaluate_xmatch_formula=_evaluate_xmatch_formula,
    formula_now=lambda: _formula_now(),
    formula_scalar_arg=_formula_scalar_arg,
    formula_today=lambda: _formula_today(),
    formula_values_arg=_formula_values_arg,
    matrix_for_formula_reference=_matrix_for_formula_reference,
    values_for_formula_reference=_values_for_formula_reference,
)


def _evaluate_excel_formula(formula: Any, **context: Any) -> Any:
    return _evaluate_excel_formula_impl(
        formula,
        runtime=_FORMULA_RUNTIME_DEPENDENCIES,
        **context,
    )


def _load_sheet_values(
    content: bytes,
    *,
    sheet_name: str | None,
    merge_cell_strategy: str = DEFAULT_EXCEL_IMPORT_MERGE_CELL_STRATEGY,
) -> tuple[str, list[str], list[list[Any]], dict[str, Any], list[dict[str, Any]]]:
    return _load_sheet_values_impl(
        content,
        sheet_name=sheet_name,
        merge_cell_strategy=merge_cell_strategy,
        formula_evaluator=_evaluate_excel_formula,
        formula_hyperlink_resolver=_formula_hyperlink_info,
    )


def build_table_from_excel_bytes(
    content: bytes,
    *,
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
    return _build_table_from_excel_bytes_impl(
        content,
        file_validator=_validate_excel_import_file,
        sheet_loader=_load_sheet_values,
        filename=filename,
        table_name=table_name,
        sheet_name=sheet_name,
        header_row=header_row,
        start_row=start_row,
        end_row=end_row,
        start_col=start_col,
        end_col=end_col,
        skip_rows=skip_rows,
        column_type_overrides=column_type_overrides,
        merge_cell_strategy=merge_cell_strategy,
    )


def build_excel_import_preview(
    content: bytes,
    *,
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
    return _build_excel_import_preview_impl(
        content,
        table_builder=build_table_from_excel_bytes,
        filename=filename,
        table_name=table_name,
        sheet_name=sheet_name,
        header_row=header_row,
        start_row=start_row,
        end_row=end_row,
        start_col=start_col,
        end_col=end_col,
        skip_rows=skip_rows,
        sample_limit=sample_limit,
        merge_cell_strategy=merge_cell_strategy,
    )


def _excel_import_error_result(exc: ExcelImportError) -> TableCommandResultV2:
    return TableCommandResultV2(
        ok=False,
        type="error",
        content=exc.message,
        error={
            "type": "excel_import_error",
            "message": exc.message,
            "reason": exc.reason,
            "detail": exc.detail,
        },
    )


def _invalid_excel_error_result(exc: Exception) -> TableCommandResultV2:
    return TableCommandResultV2(
        ok=False,
        type="error",
        content="Excel 文件解析失败",
        error={
            "type": "excel_import_error",
            "message": "Excel 文件解析失败",
            "reason": "invalid_excel_file",
            "detail": {"error": str(exc)},
        },
    )


def preview_excel_table_import_v2(
    *,
    content: bytes,
    filename: str,
    table_name: str | None = None,
    sheet_name: str | None = None,
    header_row: int | None = None,
    start_row: int | None = None,
    end_row: int | None = None,
    start_col: int | None = None,
    end_col: int | None = None,
    skip_rows: int | None = None,
    sample_limit: int = 10,
    merge_cell_strategy: str | None = None,
) -> TableCommandResultV2:
    try:
        resolved_merge_cell_strategy = _parse_merge_cell_strategy(merge_cell_strategy)
        preview = build_excel_import_preview(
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
            sample_limit=sample_limit,
            merge_cell_strategy=resolved_merge_cell_strategy,
        )
    except ExcelImportError as exc:
        return _excel_import_error_result(exc)
    except Exception as exc:  # noqa: BLE001
        return _invalid_excel_error_result(exc)

    return TableCommandResultV2(
        ok=True,
        type="preview",
        preview=preview,
        content="Excel 导入预览已生成",
        extra={
            "importPreview": preview,
            "warnings": preview["warnings"],
            "warningSummary": preview["warningSummary"],
        },
    )


def import_excel_workbook_v2(
    *,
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
    return _import_excel_workbook_v2_impl(
        content=content,
        filename=filename,
        actor_user_id=actor_user_id,
        workspace_id=workspace_id,
        table_name=table_name,
        sheet_names=sheet_names,
        header_row=header_row,
        start_row=start_row,
        end_row=end_row,
        start_col=start_col,
        end_col=end_col,
        skip_rows=skip_rows,
        column_types=column_types,
        merge_cell_strategy=merge_cell_strategy,
        sheet_options=sheet_options,
        file_validator=_validate_excel_import_file,
        visible_sheet_names_resolver=_visible_sheet_names,
        table_builder=build_table_from_excel_bytes,
        table_bootstrapper=bootstrap_table_v2,
        batch_publisher=batch_publisher,
        excel_error_result_factory=_excel_import_error_result,
        invalid_error_result_factory=_invalid_excel_error_result,
    )


def import_excel_table_v2(
    *,
    content: bytes,
    filename: str,
    actor_user_id: str,
    workspace_id: str | None = None,
    table_name: str | None = None,
    sheet_name: str | None = None,
    header_row: int | None = None,
    start_row: int | None = None,
    end_row: int | None = None,
    start_col: int | None = None,
    end_col: int | None = None,
    skip_rows: int | None = None,
    column_types: str | None = None,
    merge_cell_strategy: str | None = None,
) -> TableCommandResultV2:
    try:
        column_type_overrides = _parse_column_type_overrides(column_types)
        resolved_merge_cell_strategy = _parse_merge_cell_strategy(merge_cell_strategy)
        table, import_info = build_table_from_excel_bytes(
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
            column_type_overrides=column_type_overrides,
            merge_cell_strategy=resolved_merge_cell_strategy,
        )
    except ExcelImportError as exc:
        return _excel_import_error_result(exc)
    except Exception as exc:  # noqa: BLE001
        return _invalid_excel_error_result(exc)

    result = bootstrap_table_v2(
        table=table,
        owner_user_id=actor_user_id,
        workspace_id=workspace_id,
    )
    result.content = "Excel 导入成功"
    result.extra = {
        "importInfo": import_info,
        "warnings": import_info["warnings"],
        "warningSummary": import_info["warningSummary"],
        "diagnostics": import_info["diagnostics"],
    }
    return result
