from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.services.excel_named_ranges_v2 import FormulaNamedRanges


STANDARD_AGGREGATE_FORMULA_PATTERN = re.compile(
    r"^(SUM|SUMSQ|AVERAGE|AVERAGEA|COUNT|COUNTA|COUNTBLANK|MIN|MINA|MAX|MAXA|PRODUCT|MEDIAN|MODE|MODE\.SNGL|AVEDEV|DEVSQ|GEOMEAN|HARMEAN|SKEW|SKEW\.P|KURT|TRIMMEAN|LARGE|SMALL|PERCENTILE\.INC|PERCENTILE\.EXC|QUARTILE\.INC|QUARTILE\.EXC|STDEV\.P|STDEV\.S|VAR\.P|VAR\.S)\((.*)\)$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class FormulaRuntimeDependencies:
    evaluate_aggregate_options_formula: Any
    evaluate_arithmetic_formula: Any
    evaluate_conditional_aggregate_formula: Any
    evaluate_date_formula: Any
    evaluate_datevalue_formula: Any
    evaluate_error_fallback_formula: Any
    evaluate_financial_formula: Any
    evaluate_hlookup_formula: Any
    evaluate_index_formula: Any
    evaluate_linear_regression_formula: Any
    evaluate_lookup_formula: Any
    evaluate_match_formula: Any
    evaluate_multi_branch_formula: Any
    evaluate_multi_conditional_aggregate_formula: Any
    evaluate_numbervalue_formula: Any
    evaluate_percent_rank_formula: Any
    evaluate_rank_formula: Any
    evaluate_reference_info_formula: Any
    evaluate_relationship_stat_formula: Any
    evaluate_safe_arithmetic_node: Any
    evaluate_standard_aggregate_formula: Any
    evaluate_subtotal_formula: Any
    evaluate_sumproduct_formula: Any
    evaluate_text_concat_expression: Any
    evaluate_text_formula: Any
    evaluate_text_transform_formula: Any
    evaluate_timevalue_formula: Any
    evaluate_type_check_formula: Any
    evaluate_value_formula: Any
    evaluate_vlookup_formula: Any
    evaluate_xlookup_formula: Any
    evaluate_xmatch_formula: Any
    formula_now: Any
    formula_scalar_arg: Any
    formula_today: Any
    formula_values_arg: Any
    matrix_for_formula_reference: Any
    values_for_formula_reference: Any


def evaluate_excel_formula(
    formula: Any,
    *,
    runtime: FormulaRuntimeDependencies,
    evaluated_rows: list[list[Any]],
    current_row_values: list[Any],
    data_rows: list[list[Any]],
    current_row_number: int,
    current_column_number: int | None = None,
    current_sheet_name: str | None = None,
    workbook_data_rows: dict[str, list[list[Any]]] | None = None,
    named_ranges: FormulaNamedRanges | None = None,
) -> Any:
    if not isinstance(formula, str) or not formula.startswith("="):
        return None
    expression = formula[1:].strip()
    if not expression:
        return None

    reference_function_match = re.match(r"^(OFFSET|INDIRECT)\((.*)\)$", expression, re.IGNORECASE)
    if reference_function_match:
        reference_values = runtime.formula_values_arg(
            expression,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )
        if reference_values is not None and len(reference_values) == 1:
            return reference_values[0]
        return None

    reference_info_match = re.match(r"^(ADDRESS|ROW|COLUMN|ROWS|COLUMNS)\((.*)\)$", expression, re.IGNORECASE)
    if reference_info_match:
        function_name, args_text = reference_info_match.groups()
        return runtime.evaluate_reference_info_formula(
            function_name,
            args_text,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_column_number=current_column_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    text_match = re.match(r"^(CONCAT|CONCATENATE|TEXTJOIN|TEXT|DOLLAR|FIXED|HYPERLINK)\((.*)\)$", expression, re.IGNORECASE)
    if text_match:
        function_name, args_text = text_match.groups()
        return runtime.evaluate_text_formula(
            function_name,
            args_text,
            scalar_resolver=runtime.formula_scalar_arg,
            values_resolver=runtime.formula_values_arg,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    text_transform_match = re.match(
        r"^(LEN|LEFT|RIGHT|MID|TRIM|UPPER|LOWER|PROPER|CLEAN|CHAR|CODE|UNICODE|UNICHAR|REPT|T|N|SUBSTITUTE|REPLACE|TEXTBEFORE|TEXTAFTER|EXACT|SEARCH|FIND)\((.*)\)$",
        expression,
        re.IGNORECASE,
    )
    if text_transform_match:
        function_name, args_text = text_transform_match.groups()
        return runtime.evaluate_text_transform_formula(
            function_name,
            args_text,
            scalar_resolver=runtime.formula_scalar_arg,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    value_match = re.match(r"^VALUE\((.*)\)$", expression, re.IGNORECASE)
    if value_match:
        return runtime.evaluate_value_formula(
            value_match.group(1),
            scalar_resolver=runtime.formula_scalar_arg,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    numbervalue_match = re.match(r"^NUMBERVALUE\((.*)\)$", expression, re.IGNORECASE)
    if numbervalue_match:
        return runtime.evaluate_numbervalue_formula(
            numbervalue_match.group(1),
            scalar_resolver=runtime.formula_scalar_arg,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    datevalue_match = re.match(r"^DATEVALUE\((.*)\)$", expression, re.IGNORECASE)
    if datevalue_match:
        return runtime.evaluate_datevalue_formula(
            datevalue_match.group(1),
            scalar_resolver=runtime.formula_scalar_arg,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    timevalue_match = re.match(r"^TIMEVALUE\((.*)\)$", expression, re.IGNORECASE)
    if timevalue_match:
        return runtime.evaluate_timevalue_formula(
            timevalue_match.group(1),
            scalar_resolver=runtime.formula_scalar_arg,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    date_match = re.match(
        r"^(DATE|TIME|YEAR|MONTH|DAY|HOUR|MINUTE|SECOND|WEEKDAY|WEEKNUM|ISOWEEKNUM|EDATE|EOMONTH|DAYS|DAYS360|DATEDIF|YEARFRAC|NETWORKDAYS|NETWORKDAYS\.INTL|WORKDAY|WORKDAY\.INTL|TODAY|NOW)\((.*)\)$",
        expression,
        re.IGNORECASE,
    )
    if date_match:
        function_name, args_text = date_match.groups()
        return runtime.evaluate_date_formula(
            function_name,
            args_text,
            scalar_resolver=runtime.formula_scalar_arg,
            values_resolver=runtime.formula_values_arg,
            today_provider=runtime.formula_today,
            now_provider=runtime.formula_now,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    type_check_match = re.match(
        r"^(ISNUMBER|ISERROR|ISTEXT|ISBLANK|ISLOGICAL|ISNONTEXT|ISEVEN|ISODD)\((.*)\)$",
        expression,
        re.IGNORECASE,
    )
    if type_check_match:
        function_name, args_text = type_check_match.groups()
        return runtime.evaluate_type_check_formula(
            function_name,
            args_text,
            scalar_resolver=runtime.formula_scalar_arg,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    error_fallback_match = re.match(r"^(IFERROR|IFNA)\((.*)\)$", expression, re.IGNORECASE)
    if error_fallback_match:
        return runtime.evaluate_error_fallback_formula(
            error_fallback_match.group(2),
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    multi_branch_match = re.match(r"^(IFS|SWITCH|CHOOSE)\((.*)\)$", expression, re.IGNORECASE)
    if multi_branch_match:
        function_name, args_text = multi_branch_match.groups()
        return runtime.evaluate_multi_branch_formula(
            function_name,
            args_text,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    rank_match = re.match(r"^(RANK|RANK\.EQ|RANK\.AVG)\((.*)\)$", expression, re.IGNORECASE)
    if rank_match:
        function_name, args_text = rank_match.groups()
        return runtime.evaluate_rank_formula(
            function_name,
            args_text,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    percent_rank_match = re.match(r"^(PERCENTRANK|PERCENTRANK\.INC|PERCENTRANK\.EXC)\((.*)\)$", expression, re.IGNORECASE)
    if percent_rank_match:
        function_name, args_text = percent_rank_match.groups()
        return runtime.evaluate_percent_rank_formula(
            function_name,
            args_text,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    conditional_match = re.match(r"^(COUNTIF|SUMIF|AVERAGEIF)\((.*)\)$", expression, re.IGNORECASE)
    if conditional_match:
        function_name, args_text = conditional_match.groups()
        return runtime.evaluate_conditional_aggregate_formula(
            function_name,
            args_text,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    multi_conditional_match = re.match(r"^(COUNTIFS|SUMIFS|AVERAGEIFS|MINIFS|MAXIFS)\((.*)\)$", expression, re.IGNORECASE)
    if multi_conditional_match:
        function_name, args_text = multi_conditional_match.groups()
        return runtime.evaluate_multi_conditional_aggregate_formula(
            function_name,
            args_text,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    xmatch_match = re.match(r"^XMATCH\((.*)\)$", expression, re.IGNORECASE)
    if xmatch_match:
        return runtime.evaluate_xmatch_formula(
            xmatch_match.group(1),
            scalar_resolver=runtime.formula_scalar_arg,
            values_resolver=runtime.formula_values_arg,
            matrix_resolver=runtime.matrix_for_formula_reference,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    lookup_match = re.match(r"^LOOKUP\((.*)\)$", expression, re.IGNORECASE)
    if lookup_match:
        return runtime.evaluate_lookup_formula(
            lookup_match.group(1),
            scalar_resolver=runtime.formula_scalar_arg,
            values_resolver=runtime.formula_values_arg,
            matrix_resolver=runtime.matrix_for_formula_reference,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    match_match = re.match(r"^MATCH\((.*)\)$", expression, re.IGNORECASE)
    if match_match:
        return runtime.evaluate_match_formula(
            match_match.group(1),
            scalar_resolver=runtime.formula_scalar_arg,
            values_resolver=runtime.formula_values_arg,
            matrix_resolver=runtime.matrix_for_formula_reference,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    index_match = re.match(r"^INDEX\((.*)\)$", expression, re.IGNORECASE)
    if index_match:
        return runtime.evaluate_index_formula(
            index_match.group(1),
            scalar_resolver=runtime.formula_scalar_arg,
            values_resolver=runtime.formula_values_arg,
            matrix_resolver=runtime.matrix_for_formula_reference,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    vlookup_match = re.match(r"^VLOOKUP\((.*)\)$", expression, re.IGNORECASE)
    if vlookup_match:
        return runtime.evaluate_vlookup_formula(
            vlookup_match.group(1),
            scalar_resolver=runtime.formula_scalar_arg,
            values_resolver=runtime.formula_values_arg,
            matrix_resolver=runtime.matrix_for_formula_reference,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    hlookup_match = re.match(r"^HLOOKUP\((.*)\)$", expression, re.IGNORECASE)
    if hlookup_match:
        return runtime.evaluate_hlookup_formula(
            hlookup_match.group(1),
            scalar_resolver=runtime.formula_scalar_arg,
            values_resolver=runtime.formula_values_arg,
            matrix_resolver=runtime.matrix_for_formula_reference,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    xlookup_match = re.match(r"^XLOOKUP\((.*)\)$", expression, re.IGNORECASE)
    if xlookup_match:
        return runtime.evaluate_xlookup_formula(
            xlookup_match.group(1),
            scalar_resolver=runtime.formula_scalar_arg,
            values_resolver=runtime.formula_values_arg,
            matrix_resolver=runtime.matrix_for_formula_reference,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    sumproduct_match = re.match(r"^SUMPRODUCT\((.*)\)$", expression, re.IGNORECASE)
    if sumproduct_match:
        return runtime.evaluate_sumproduct_formula(
            sumproduct_match.group(1),
            scalar_resolver=runtime.formula_scalar_arg,
            values_resolver=runtime.formula_values_arg,
            matrix_resolver=runtime.matrix_for_formula_reference,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    subtotal_match = re.match(r"^SUBTOTAL\((.*)\)$", expression, re.IGNORECASE)
    if subtotal_match:
        return runtime.evaluate_subtotal_formula(
            subtotal_match.group(1),
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    aggregate_options_match = re.match(r"^AGGREGATE\((.*)\)$", expression, re.IGNORECASE)
    if aggregate_options_match:
        return runtime.evaluate_aggregate_options_formula(
            aggregate_options_match.group(1),
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    relationship_stat_match = re.match(
        r"^(CORREL|PEARSON|RSQ|COVAR|COVARIANCE\.P|COVARIANCE\.S|SUMXMY2|SUMX2MY2|SUMX2PY2)\((.*)\)$",
        expression,
        re.IGNORECASE,
    )
    if relationship_stat_match:
        function_name, args_text = relationship_stat_match.groups()
        return runtime.evaluate_relationship_stat_formula(
            function_name,
            args_text,
            scalar_resolver=runtime.formula_scalar_arg,
            values_resolver=runtime.formula_values_arg,
            matrix_resolver=runtime.matrix_for_formula_reference,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    linear_regression_match = re.match(
        r"^(SLOPE|INTERCEPT|FORECAST|FORECAST\.LINEAR|STEYX)\((.*)\)$",
        expression,
        re.IGNORECASE,
    )
    if linear_regression_match:
        function_name, args_text = linear_regression_match.groups()
        return runtime.evaluate_linear_regression_formula(
            function_name,
            args_text,
            scalar_resolver=runtime.formula_scalar_arg,
            values_resolver=runtime.formula_values_arg,
            matrix_resolver=runtime.matrix_for_formula_reference,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    financial_match = re.match(
        r"^(PMT|PV|FV|NPV|XNPV|IRR|XIRR|MIRR|NPER|RATE|IPMT|PPMT|CUMIPMT|CUMPRINC|EFFECT|NOMINAL|SLN|SYD|DDB|DB)\((.*)\)$",
        expression,
        re.IGNORECASE,
    )
    if financial_match:
        function_name, args_text = financial_match.groups()
        return runtime.evaluate_financial_formula(
            function_name,
            args_text,
            scalar_resolver=runtime.formula_scalar_arg,
            values_resolver=runtime.formula_values_arg,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    aggregate_match = STANDARD_AGGREGATE_FORMULA_PATTERN.match(expression)
    if aggregate_match:
        function_name, args_text = aggregate_match.groups()
        return runtime.evaluate_standard_aggregate_formula(
            function_name,
            args_text,
            scalar_resolver=runtime.formula_scalar_arg,
            values_resolver=runtime.formula_values_arg,
            reference_values_resolver=runtime.values_for_formula_reference,
            evaluated_rows=evaluated_rows,
            current_row_values=current_row_values,
            data_rows=data_rows,
            current_row_number=current_row_number,
            current_sheet_name=current_sheet_name,
            workbook_data_rows=workbook_data_rows,
            named_ranges=named_ranges,
        )

    text_concat_value = runtime.evaluate_text_concat_expression(
        expression,
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
    )
    if text_concat_value is not None:
        return text_concat_value

    return runtime.evaluate_arithmetic_formula(
        expression,
        evaluated_rows=evaluated_rows,
        current_row_values=current_row_values,
        data_rows=data_rows,
        current_row_number=current_row_number,
        current_sheet_name=current_sheet_name,
        workbook_data_rows=workbook_data_rows,
        named_ranges=named_ranges,
        safe_arithmetic_evaluator=runtime.evaluate_safe_arithmetic_node,
    )
