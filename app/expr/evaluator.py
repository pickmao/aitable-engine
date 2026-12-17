from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Any

from app.expr.validation import (
    _AGGREGATE_FUNCTIONS,
    _ALL_ALLOWED_FUNCTIONS,
    _validate_ast,
)


@dataclass
class EvalContext:
    """
    公式求值上下文，用于跨行聚合。

    - all_row_cells: 所有行的单元格数据列表 [{ column_key: value }, ...]
    - current_row_index: 当前正在求值的行索引（预留用于 PREV/LAG 等函数）
    - raw_cells: 原始单元格值（保留字符串等非数字值，用于字符串函数）
    """
    all_row_cells: list[dict[str, Any]]
    current_row_index: int = 0
    raw_cells: dict[str, Any] | None = None
    aggregate_cacheable_columns: frozenset[str] | None = None
    aggregate_values: dict[tuple[str, str], Any] = field(default_factory=dict)

def _to_number(v: Any) -> float | None:
    """将单元格值转为数字，无法转换返回 None。"""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except (ValueError, TypeError):
        return None

def _column_numeric_series(key: str, all_row_cells: list[dict[str, Any]]) -> list[float]:
    """
    从所有行中收集指定列的数值序列（用于聚合函数）。
    忽略无法转换为数字的值。
    """
    values: list[float] = []
    for cells in all_row_cells:
        v = cells.get(key)
        n = _to_number(v)
        if n is not None:
            values.append(n)
    return values

def _eval_node(
    node: ast.AST,
    ns: dict[str, Any],
    context: EvalContext | None = None,
    col_keys: list[str] | None = None,
    raw_ns: dict[str, Any] | None = None,
) -> Any:
    """
    安全求值 AST 节点。

    Args:
        node: AST 节点
        ns: 命名空间（变量和函数映射，数字版本）
        context: 求值上下文（用于跨行聚合）
        col_keys: 列 key 列表
        raw_ns: 原始值命名空间（用于字符串函数）
    """
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return ns.get(node.id)
    if isinstance(node, ast.BinOp):
        left = _eval_node(node.left, ns, context, col_keys, raw_ns)
        right = _eval_node(node.right, ns, context, col_keys, raw_ns)
        if left is None or right is None:
            return None
        if type(node.op) == ast.Add:
            return left + right
        if type(node.op) == ast.Sub:
            return left - right
        if type(node.op) == ast.Mult:
            return left * right
        if type(node.op) == ast.Div:
            return left / right if right != 0 else None
        return None
    if isinstance(node, ast.UnaryOp):
        if type(node.op) == ast.USub:
            v = _eval_node(node.operand, ns, context, col_keys, raw_ns)
            return -v if v is not None else None
        return None
    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, ns, context, col_keys, raw_ns)
        if left is None:
            return None
        for op, comp in zip(node.ops, node.comparators):
            right = _eval_node(comp, ns, context, col_keys, raw_ns)
            if right is None:
                return None
            if type(op) == ast.Eq:
                if left != right:
                    return False
            elif type(op) == ast.NotEq:
                if left == right:
                    return False
            elif type(op) == ast.Lt:
                if not (left < right):
                    return False
            elif type(op) == ast.LtE:
                if not (left <= right):
                    return False
            elif type(op) == ast.Gt:
                if not (left > right):
                    return False
            elif type(op) == ast.GtE:
                if not (left >= right):
                    return False
            left = right
        return True
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name):
            return None
        name = node.func.id

        # 跨行聚合函数
        if name in _AGGREGATE_FUNCTIONS:
            if not context or not node.args:
                return None
            if not isinstance(node.args[0], ast.Name):
                return None
            col_key = node.args[0].id
            cache_key = (name, col_key)
            use_cache = (
                context.aggregate_cacheable_columns is not None
                and col_key in context.aggregate_cacheable_columns
            )
            if use_cache and cache_key in context.aggregate_values:
                return context.aggregate_values[cache_key]
            values = _column_numeric_series(col_key, context.all_row_cells)
            if not values:
                result = 0 if name == "COLCOUNT" else None
            elif name == "COLSUM":
                result = sum(values)
            elif name == "COLAVG":
                result = sum(values) / len(values)
            elif name == "COLMIN":
                result = min(values)
            elif name == "COLMAX":
                result = max(values)
            elif name == "COLCOUNT":
                result = len(values)
            else:
                result = None
            if use_cache:
                context.aggregate_values[cache_key] = result
            return result

        # 字符串函数：CONCAT 对列引用用原始单元格值，避免数字被转成 0.0/123.0 再拼接
        if name == "CONCAT":
            parts: list[str] = []
            for arg_node in node.args:
                if isinstance(arg_node, ast.Name) and raw_ns is not None:
                    v = raw_ns.get(arg_node.id)
                    parts.append("" if v is None else str(v))
                else:
                    v = _eval_node(arg_node, ns, context, col_keys, raw_ns)
                    parts.append("" if v is None else str(v))
            return "".join(parts)
        if name == "TRIM":
            if not node.args:
                return ""
            # 获取原始值
            if isinstance(node.args[0], ast.Name) and raw_ns:
                arg = raw_ns.get(node.args[0].id)
            else:
                arg = _eval_node(node.args[0], ns, context, col_keys, raw_ns)
            return str(arg).strip() if arg is not None else ""
        if name == "LEN":
            if not node.args:
                return 0
            # 获取原始值
            if isinstance(node.args[0], ast.Name) and raw_ns:
                arg = raw_ns.get(node.args[0].id)
            else:
                arg = _eval_node(node.args[0], ns, context, col_keys, raw_ns)
            return len(str(arg)) if arg is not None else 0

        # 基础函数
        args = [_eval_node(a, ns, context, col_keys, raw_ns) for a in node.args]
        if any(a is None for a in args):
            return None
        if name == "ROUND":
            return round(args[0], int(args[1])) if len(args) == 2 else round(args[0])
        if name == "IF":
            return args[1] if args[0] else args[2] if len(args) >= 3 else None
        if name == "MIN":
            return min(args)
        if name == "MAX":
            return max(args)
        if name == "ABS":
            return abs(args[0])
        return None
    return None

class ExpressionEngine:
    """
    公式与聚合计算执行层。
    所有公式计算在后端统一执行，前端只做展示。
    """

    def __init__(self) -> None:
        # evaluate_table reuses one engine for every row. Keeping this cache
        # instance-local avoids reparsing and revalidating the same expression
        # for every cell without leaking expressions across requests.
        self._compiled_exprs: dict[tuple[str, tuple[str, ...]], ast.Expression] = {}

    def _compile_expr(self, expr: str, column_keys: list[str]) -> ast.Expression:
        normalized_expr = expr.strip()
        if not normalized_expr:
            raise ValueError("表达式不能为空")
        cache_key = (normalized_expr, tuple(column_keys))
        cached = self._compiled_exprs.get(cache_key)
        if cached is not None:
            return cached
        allowed = set(column_keys) | _ALL_ALLOWED_FUNCTIONS
        try:
            tree = ast.parse(normalized_expr, mode="eval")
        except SyntaxError as exc:
            raise ValueError(f"表达式语法错误: {exc}") from exc
        _validate_ast(tree, allowed, column_keys)
        self._compiled_exprs[cache_key] = tree
        return tree

    def validate_expr(self, expr: str, column_keys: list[str]) -> None:
        """
        校验表达式是否合法：仅引用 column_keys 与白名单函数，仅含允许的运算符。
        不合法时抛出 ValueError。
        """
        self._compile_expr(expr, column_keys)

    def evaluate_row(
        self,
        expr: str,
        cells: dict[str, Any],
        context: EvalContext | None = None,
        col_keys: list[str] | None = None,
    ) -> Any:
        """
        对单行单元格求值。cells 为 { column_key: value }。
        返回计算结果（通常为 number）；若依赖值为空或表达式错误，返回 None。

        Args:
            expr: 表达式字符串
            cells: 当前行的单元格数据 { column_key: value }
            context: 求值上下文（用于跨行聚合）
            col_keys: 列 key 列表（用于校验）
        """
        column_keys = col_keys or list(cells.keys())
        tree = self._compile_expr(expr, column_keys)

        # 构建命名空间：保留原始值用于字符串函数，同时提供数字版本用于算术
        namespace: dict[str, Any] = {}
        raw_namespace: dict[str, Any] = {}

        for k, v in cells.items():
            raw_namespace[k] = v  # 保留原始值
            n = _to_number(v)
            namespace[k] = n if n is not None else 0.0

        # 更新上下文中的原始值
        if context:
            context.raw_cells = raw_namespace

        # 基础函数
        namespace["ROUND"] = round
        namespace["IF"] = lambda c, a, b: a if c else b
        namespace["MIN"] = min
        namespace["MAX"] = max
        namespace["ABS"] = abs
        # 字符串函数
        namespace["CONCAT"] = lambda *args: "".join(str(a) if a is not None else "" for a in args)
        namespace["TRIM"] = lambda s: str(s).strip() if s is not None else ""
        namespace["LEN"] = lambda s: len(str(s)) if s is not None else 0

        try:
            result = _eval_node(tree.body, namespace, context, col_keys or list(cells.keys()), raw_namespace)
            return result if result is not None else None
        except Exception:
            return None
