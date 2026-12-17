from __future__ import annotations

import ast


_ALLOWED_FUNCTIONS = frozenset({"ROUND", "IF", "MIN", "MAX", "ABS"})
_AGGREGATE_FUNCTIONS = frozenset({"COLSUM", "COLAVG", "COLMIN", "COLMAX", "COLCOUNT"})
_STRING_FUNCTIONS = frozenset({"CONCAT", "TRIM", "LEN"})
_ALL_ALLOWED_FUNCTIONS = _ALLOWED_FUNCTIONS | _AGGREGATE_FUNCTIONS | _STRING_FUNCTIONS


def _collect_names(node: ast.AST) -> set[str]:
    """从 AST 中收集所有 Name 节点标识符。"""
    names: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            names.add(child.id)
    return names

def _collect_refs_in_expr(expr: str) -> set[str]:
    """
    从表达式字符串中收集引用的列 key（用于依赖排序）。
    包括普通变量引用和聚合函数参数中的列 key。
    """
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        return set()
    names = _collect_names(tree)
    # 排除所有函数名
    return names - _ALL_ALLOWED_FUNCTIONS

def _has_aggregate_function(expr: str) -> bool:
    """通过 AST 检查表达式是否调用了跨行聚合函数。"""
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in _AGGREGATE_FUNCTIONS:
                return True
    return False

def _validate_ast(node: ast.AST, allowed_names: set[str], column_keys: list[str] | None = None) -> None:
    """
    递归检查 AST 只包含允许的节点类型和名称。

    Args:
        node: AST 节点
        allowed_names: 允许的标识符集合（列 key + 函数名）
        column_keys: 列 key 列表，用于校验聚合函数参数
    """
    if isinstance(node, ast.Constant):
        # 支持数字和字符串字面量（字符串函数需要）
        if not isinstance(node.value, (int, float, str)):
            raise ValueError("表达式只允许数字或字符串字面量")
        return
    if isinstance(node, ast.Name):
        if node.id not in allowed_names:
            raise ValueError(f"未允许的标识符: {node.id}")
        return
    if isinstance(node, ast.BinOp):
        if type(node.op) not in (ast.Add, ast.Sub, ast.Mult, ast.Div):
            raise ValueError("只允许 + - * / 运算符")
        _validate_ast(node.left, allowed_names, column_keys)
        _validate_ast(node.right, allowed_names, column_keys)
        return
    if isinstance(node, ast.UnaryOp):
        if type(node.op) != ast.USub:
            raise ValueError("只允许单目负号 -")
        _validate_ast(node.operand, allowed_names, column_keys)
        return
    if isinstance(node, ast.Compare):
        _validate_ast(node.left, allowed_names, column_keys)
        for c in node.comparators:
            _validate_ast(c, allowed_names, column_keys)
        return
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name):
            raise ValueError("只允许调用白名单函数")
        func_name = node.func.id
        if func_name not in _ALL_ALLOWED_FUNCTIONS:
            raise ValueError(f"未允许的函数: {func_name}")
        # 聚合函数特殊校验：第一个参数必须是列 key（ast.Name）
        if func_name in _AGGREGATE_FUNCTIONS:
            if len(node.args) != 1:
                raise ValueError(f"{func_name} 必须有一个参数")
            if not isinstance(node.args[0], ast.Name):
                raise ValueError(f"{func_name} 参数必须是列名")
            if column_keys and node.args[0].id not in column_keys:
                raise ValueError(f"{func_name} 参数 {node.args[0].id} 不是有效的列名")
            # 聚合函数参数不需要递归校验（已经是列名）
            return
        # 普通函数：递归校验参数
        for arg in node.args:
            _validate_ast(arg, allowed_names, column_keys)
        for kw in node.keywords:
            _validate_ast(kw.value, allowed_names, column_keys)
        return
    if isinstance(node, ast.Expression):
        _validate_ast(node.body, allowed_names, column_keys)
        return
    raise ValueError(f"不支持的表达式节点: {type(node).__name__}")
