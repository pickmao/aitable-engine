from __future__ import annotations

import logging
from copy import deepcopy
from typing import Any

from app.expr.evaluator import EvalContext, ExpressionEngine, _to_number
from app.expr.validation import _collect_refs_in_expr, _has_aggregate_function


logger = logging.getLogger(__name__)


def _formula_column_order(columns: list[dict]) -> list[int]:
    """按公式列依赖拓扑排序返回列下标（仅 formula 列）。存在循环依赖时抛出 ValueError。"""
    col_keys = [c.get("key") or f"col_{i}" for i, c in enumerate(columns)]
    formula_indices = [i for i, c in enumerate(columns) if c.get("type") == "formula" and c.get("expr")]
    if not formula_indices:
        return []
    refs: dict[int, set[str]] = {}
    for i in formula_indices:
        expr = columns[i].get("expr") or ""
        refs[i] = _collect_refs_in_expr(expr)
    key_to_idx = {col_keys[j]: j for j in range(len(columns))}
    order: list[int] = []
    done: set[int] = set()
    visiting: set[int] = set()

    def visit(idx: int) -> None:
        if idx in done:
            return
        if idx in visiting:
            k = col_keys[idx] if idx < len(col_keys) else str(idx)
            raise ValueError(f"公式列存在循环依赖（列 key: {k!r}）")
        visiting.add(idx)
        try:
            for ref in refs.get(idx, set()):
                j = key_to_idx.get(ref)
                if j is not None and j in refs and j not in done:
                    visit(j)
        finally:
            visiting.discard(idx)
        done.add(idx)
        order.append(idx)

    for idx in formula_indices:
        visit(idx)
    return order

def _get_rows_cells(table: dict) -> list[dict[str, Any]]:
    """统一取行数据：v2 为 rows[].cells，v1/旧为 rows_sample/sample_rows 的每项。"""
    raw = table.get("rows")
    if raw and isinstance(raw, list):
        return [r.get("cells", r) if isinstance(r, dict) else r for r in raw]
    raw = table.get("rows_sample") or table.get("sample_rows") or []
    return [r if isinstance(r, dict) else {} for r in raw]

def compute_summaries(table: dict) -> dict[str, Any]:
    """
    根据 table 的 summaries 定义，对当前行数据做聚合。
    返回 { summary.key: 计算值 }。
    """
    summaries = table.get("summaries") or []
    columns = table.get("columns") or []
    col_keys = [c.get("key") or f"col_{i}" for i, c in enumerate(columns)]
    key_to_idx = {k: i for i, k in enumerate(col_keys)}
    rows_cells = _get_rows_cells(table)
    result: dict[str, Any] = {}
    for s in summaries:
        if not isinstance(s, dict):
            continue
        field = s.get("field")
        stype = (s.get("type") or "sum").lower()
        skey = s.get("key") or field or "unknown"
        idx = key_to_idx.get(field) if field else None
        if idx is None:
            result[skey] = None
            continue
        values: list[float] = []
        for cells in rows_cells:
            v = cells.get(col_keys[idx]) if idx < len(col_keys) else None
            n = _to_number(v)
            if n is not None:
                values.append(n)
        if stype == "sum":
            result[skey] = sum(values) if values else None
        elif stype == "avg":
            result[skey] = (sum(values) / len(values)) if values else None
        elif stype == "min":
            result[skey] = min(values) if values else None
        elif stype == "max":
            result[skey] = max(values) if values else None
        elif stype == "count":
            result[skey] = len(values)
        else:
            result[skey] = None
    return result

def evaluate_table(table: dict) -> dict:
    """
    对表格执行公式列计算与聚合，返回新 table（深拷贝）。
    - 按依赖顺序逐列计算公式列，写入每行的 cells；
    - 支持跨行聚合函数（COLSUM/COLAVG/COLMIN/COLMAX/COLCOUNT）；
    - 不修改 table.summaries 结构，聚合结果可放在 table.summaryValues（调用方可按需挂载）。

    语义说明：
    - 跨行聚合函数读取的是「全表已计算完毕的值」（两轮计算）。
    - 若聚合函数引用的列也是公式列，该列必须在拓扑序中先于当前列。
    - 第一轮：计算所有不依赖聚合的公式列；
    - 第二轮：计算依赖聚合的公式列（此时聚合能看到全表已计算的值）。
    """
    table = deepcopy(table)
    columns = table.get("columns") or []
    rows_cells = _get_rows_cells(table)
    if not rows_cells:
        return table
    col_keys = [c.get("key") or f"col_{i}" for i, c in enumerate(columns)]
    formula_order = _formula_column_order(columns)
    engine = ExpressionEngine()

    # 分类公式列：是否使用聚合函数
    aggregate_indices: list[int] = []
    non_aggregate_indices: list[int] = []
    for idx in formula_order:
        expr = columns[idx].get("expr") or ""
        if _has_aggregate_function(expr):
            aggregate_indices.append(idx)
        else:
            non_aggregate_indices.append(idx)

    # 创建求值上下文（共享 rows_cells 引用）
    # Aggregate-formula output columns are still changing during the second
    # pass, so they deliberately keep the legacy dynamic scan semantics.
    # Base columns and first-pass formula columns are stable and can safely
    # reuse one aggregate value for every row in this evaluation.
    aggregate_output_keys = frozenset(col_keys[idx] for idx in aggregate_indices)
    context = EvalContext(
        all_row_cells=rows_cells,
        aggregate_cacheable_columns=frozenset(col_keys) - aggregate_output_keys,
    )

    # 第一轮：计算不依赖聚合的公式列
    for row_idx, row_cells in enumerate(rows_cells):
        context.current_row_index = row_idx
        for idx in non_aggregate_indices:
            col = columns[idx]
            expr = col.get("expr")
            if not expr:
                continue
            try:
                val = engine.evaluate_row(expr, row_cells, context, col_keys)
                key = col_keys[idx]
                row_cells[key] = val
            except Exception as exc:
                logger.warning("公式求值失败: row=%d col=%s expr=%r — %s", row_idx, col_keys[idx], expr, exc)

    # 第二轮：计算依赖聚合的公式列（此时聚合能看到全表已计算的值）
    for row_idx, row_cells in enumerate(rows_cells):
        context.current_row_index = row_idx
        for idx in aggregate_indices:
            col = columns[idx]
            expr = col.get("expr")
            if not expr:
                continue
            try:
                val = engine.evaluate_row(expr, row_cells, context, col_keys)
                key = col_keys[idx]
                row_cells[key] = val
            except Exception as exc:
                logger.warning("聚合公式求值失败: row=%d col=%s expr=%r — %s", row_idx, col_keys[idx], expr, exc)

    summary_vals = compute_summaries(table)
    if summary_vals:
        table["summaryValues"] = summary_vals
    if table.get("rows") and isinstance(table["rows"], list):
        for i, row in enumerate(table["rows"]):
            if isinstance(row, dict) and i < len(rows_cells):
                row["cells"] = rows_cells[i]
    elif table.get("rows_sample") is not None:
        table["rows_sample"] = rows_cells
    elif table.get("rows") is None and table.get("rows_sample") is None:
        table["rows"] = [{"id": f"row_{i}", "cells": c} for i, c in enumerate(rows_cells)]
    return table
