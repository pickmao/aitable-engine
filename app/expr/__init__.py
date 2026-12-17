"""
app.expr — 表达式计算执行层（ExprLang v1）

所有公式与聚合在后端统一执行，前端只做展示。
"""

from app.expr.engine import ExpressionEngine, compute_summaries, evaluate_table

__all__ = ["ExpressionEngine", "compute_summaries", "evaluate_table"]
