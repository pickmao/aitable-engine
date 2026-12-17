"""Compatibility facade for expression validation and evaluation."""

from app.expr.evaluator import (
    EvalContext,
    ExpressionEngine,
    _column_numeric_series,
    _eval_node,
    _to_number,
)
from app.expr.table_runtime import (
    _formula_column_order,
    _get_rows_cells,
    compute_summaries,
    evaluate_table,
)
from app.expr.validation import (
    _AGGREGATE_FUNCTIONS,
    _ALL_ALLOWED_FUNCTIONS,
    _ALLOWED_FUNCTIONS,
    _STRING_FUNCTIONS,
    _collect_names,
    _collect_refs_in_expr,
    _has_aggregate_function,
    _validate_ast,
)

__all__ = [
    "EvalContext",
    "ExpressionEngine",
    "compute_summaries",
    "evaluate_table",
]
