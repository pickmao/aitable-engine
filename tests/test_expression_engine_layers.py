from __future__ import annotations

import pytest

from app.expr import evaluator
from app.expr.engine import EvalContext, ExpressionEngine, compute_summaries, evaluate_table


def test_expression_validation_and_row_evaluation() -> None:
    engine = ExpressionEngine()
    engine.validate_expr("ROUND(price * qty, 2)", ["price", "qty"])
    with pytest.raises(ValueError):
        engine.validate_expr("__import__('os')", ["price"])

    assert engine.evaluate_row(
        "ROUND(price * qty, 2)",
        {"price": 2.5, "qty": 4},
    ) == 10.0
    assert engine.evaluate_row(
        "CONCAT(name, '-', qty)",
        {"name": "Item", "qty": 4},
    ) == "Item-4"


def test_eval_context_supports_cross_row_aggregates() -> None:
    rows = [{"amount": 2}, {"amount": 3}, {"amount": None}]
    context = EvalContext(all_row_cells=rows)
    assert ExpressionEngine().evaluate_row(
        "COLSUM(amount)",
        rows[0],
        context,
        ["amount"],
    ) == 5.0


def test_table_runtime_computes_formula_columns_and_summaries() -> None:
    table = {
        "columns": [
            {"key": "price"},
            {"key": "qty"},
            {"key": "total", "type": "formula", "expr": "price * qty"},
        ],
        "rows": [
            {"id": "r1", "cells": {"price": 2, "qty": 3}},
            {"id": "r2", "cells": {"price": 4, "qty": 2}},
        ],
        "summaries": [{"key": "grand_total", "field": "total", "type": "sum"}],
    }

    evaluated = evaluate_table(table)

    assert [row["cells"]["total"] for row in evaluated["rows"]] == [6.0, 8.0]
    assert evaluated["summaryValues"] == {"grand_total": 14.0}
    assert compute_summaries(evaluated) == {"grand_total": 14.0}


def test_table_runtime_reuses_compiled_formula_for_all_rows(monkeypatch) -> None:
    parse_calls = 0
    original_parse = evaluator.ast.parse

    def counting_parse(*args, **kwargs):
        nonlocal parse_calls
        parse_calls += 1
        return original_parse(*args, **kwargs)

    monkeypatch.setattr(evaluator.ast, "parse", counting_parse)
    table = {
        "columns": [
            {"key": "price"},
            {"key": "qty"},
            {"key": "total", "type": "formula", "expr": "price * qty"},
        ],
        "rows": [
            {"id": f"r{index}", "cells": {"price": index + 1, "qty": 2}}
            for index in range(20)
        ],
    }

    evaluated = evaluate_table(table)

    assert evaluated["rows"][-1]["cells"]["total"] == 40.0
    # Dependency ordering, aggregate classification and compilation each
    # parse the expression once; row count must not add more parses.
    assert parse_calls == 3


def test_table_runtime_scans_stable_aggregate_column_once(monkeypatch) -> None:
    series_calls = 0
    original_series = evaluator._column_numeric_series

    def counting_series(key, rows):
        nonlocal series_calls
        series_calls += 1
        return original_series(key, rows)

    monkeypatch.setattr(evaluator, "_column_numeric_series", counting_series)
    table = {
        "columns": [
            {"key": "amount"},
            {"key": "doubled", "type": "formula", "expr": "amount * 2"},
            {"key": "total", "type": "formula", "expr": "COLSUM(doubled)"},
        ],
        "rows": [
            {"id": f"r{index}", "cells": {"amount": index + 1}}
            for index in range(20)
        ],
    }

    evaluated = evaluate_table(table)

    assert [row["cells"]["total"] for row in evaluated["rows"]] == [420.0] * 20
    assert series_calls == 1
