from __future__ import annotations

import ast
import math
import operator
import random
from statistics import NormalDist
from typing import Any

from app.services.excel_formula_numbers_v2 import (
    ceiling_math,
    floor_math,
    formula_nonnegative_int,
    round_away_from_zero,
    round_half_away_from_zero,
    round_toward_zero,
    to_formula_a_number,
)
from app.services.excel_formula_statistics_v2 import (
    kurt_sample,
    mode_single,
    skew_population,
    skew_sample,
    trimmean,
)


SAFE_ARITHMETIC_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}
SAFE_COMPARISON_OPERATORS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}

def formula_random() -> float:
    return random.random()


def formula_randbetween(bottom: int, top: int) -> int:
    return random.randint(bottom, top)

def formula_ast_function_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id.upper()
    if isinstance(node, ast.Attribute):
        parent_name = formula_ast_function_name(node.value)
        if parent_name is None:
            return None
        return f"{parent_name}.{node.attr}".upper()
    return None


def formula_bool_argument(value: Any, function_name: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    raise ValueError(f"{function_name} requires a logical argument")


def evaluate_safe_arithmetic_node(
    node: ast.AST,
    *,
    random_func: Any = None,
    randbetween_func: Any = None,
) -> Any:
    random_func = random_func or formula_random
    randbetween_func = randbetween_func or formula_randbetween

    def evaluate(child: ast.AST) -> Any:
        return evaluate_safe_arithmetic_node(
            child,
            random_func=random_func,
            randbetween_func=randbetween_func,
        )

    if isinstance(node, ast.Expression):
        return evaluate(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id.upper() == "TRUE":
            return True
        if node.id.upper() == "FALSE":
            return False
        raise ValueError("unsupported name")
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = evaluate(node.operand)
        if isinstance(value, bool):
            raise ValueError("boolean cannot be used as unary operand")
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp) and type(node.op) in SAFE_ARITHMETIC_OPERATORS:
        left = evaluate(node.left)
        right = evaluate(node.right)
        if isinstance(left, (bool, str)) or isinstance(right, (bool, str)):
            raise ValueError("boolean or text cannot be used as arithmetic operand")
        return SAFE_ARITHMETIC_OPERATORS[type(node.op)](left, right)
    if isinstance(node, ast.Compare):
        left = evaluate(node.left)
        for op, comparator in zip(node.ops, node.comparators):
            right = evaluate(comparator)
            compare_func = SAFE_COMPARISON_OPERATORS.get(type(op))
            if compare_func is None or not compare_func(left, right):
                return False
            left = right
        return True
    if isinstance(node, ast.Call):
        function_name = formula_ast_function_name(node.func)
        if function_name is None:
            raise ValueError("unsupported function call")
        args = [evaluate(arg) for arg in node.args]
        if function_name == "TRUE":
            if args:
                raise ValueError("TRUE requires no arguments")
            return True
        if function_name == "FALSE":
            if args:
                raise ValueError("FALSE requires no arguments")
            return False
        if function_name == "IF":
            if len(args) != 3:
                raise ValueError("IF requires three arguments")
            return args[1] if bool(args[0]) else args[2]
        if function_name == "AND":
            if not args:
                raise ValueError("AND requires at least one argument")
            return all(bool(arg) for arg in args)
        if function_name == "OR":
            if not args:
                raise ValueError("OR requires at least one argument")
            return any(bool(arg) for arg in args)
        if function_name == "XOR":
            if not args:
                raise ValueError("XOR requires at least one argument")
            return sum(1 for arg in args if bool(arg)) % 2 == 1
        if function_name == "NOT":
            if len(args) != 1:
                raise ValueError("NOT requires one argument")
            return not bool(args[0])
        if function_name == "RAND":
            if args:
                raise ValueError("RAND requires no arguments")
            return random_func()
        if function_name == "RANDBETWEEN":
            if len(args) != 2:
                raise ValueError("RANDBETWEEN requires two arguments")
            if isinstance(args[0], bool) or isinstance(args[1], bool):
                raise ValueError("RANDBETWEEN requires numeric bounds")
            bottom = math.ceil(float(args[0]))
            top = math.floor(float(args[1]))
            if bottom > top:
                raise ValueError("RANDBETWEEN requires bottom not greater than top")
            return randbetween_func(bottom, top)
        if function_name == "ROUND":
            if len(args) not in (1, 2):
                raise ValueError("ROUND requires one or two arguments")
            precision = int(args[1]) if len(args) == 2 else 0
            return round_half_away_from_zero(float(args[0]), precision)
        if function_name == "ROUNDUP":
            if len(args) not in (1, 2):
                raise ValueError("ROUNDUP requires one or two arguments")
            precision = int(args[1]) if len(args) == 2 else 0
            return round_away_from_zero(float(args[0]), precision)
        if function_name == "ROUNDDOWN":
            if len(args) not in (1, 2):
                raise ValueError("ROUNDDOWN requires one or two arguments")
            precision = int(args[1]) if len(args) == 2 else 0
            return round_toward_zero(float(args[0]), precision)
        if function_name == "TRUNC":
            if len(args) not in (1, 2):
                raise ValueError("TRUNC requires one or two arguments")
            precision = int(args[1]) if len(args) == 2 else 0
            return round_toward_zero(float(args[0]), precision)
        if function_name == "ABS":
            if len(args) != 1:
                raise ValueError("ABS requires one argument")
            return abs(float(args[0]))
        if function_name == "SIGN":
            if len(args) != 1:
                raise ValueError("SIGN requires one argument")
            value = float(args[0])
            if value > 0:
                return 1
            if value < 0:
                return -1
            return 0
        if function_name in {"EVEN", "ODD"}:
            if len(args) != 1:
                raise ValueError(f"{function_name} requires one argument")
            value = float(args[0])
            rounded = math.ceil(abs(value))
            if function_name == "EVEN" and rounded % 2:
                rounded += 1
            if function_name == "ODD" and not rounded % 2:
                rounded += 1
            return rounded if value >= 0 else -rounded
        if function_name == "MROUND":
            if len(args) != 2:
                raise ValueError("MROUND requires two arguments")
            value = float(args[0])
            multiple = float(args[1])
            if multiple == 0:
                return 0
            if value * multiple < 0:
                raise ValueError("MROUND requires number and multiple with same sign")
            quotient = abs(value / multiple)
            rounded = math.floor(quotient + 0.5) * abs(multiple)
            return rounded if value >= 0 else -rounded
        if function_name in {"CEILING", "FLOOR"}:
            if len(args) not in (1, 2):
                raise ValueError(f"{function_name} requires one or two arguments")
            value = float(args[0])
            significance = float(args[1]) if len(args) == 2 else 1.0
            if significance == 0:
                raise ValueError(f"{function_name} requires non-zero significance")
            if value * significance < 0:
                raise ValueError(f"{function_name} requires number and significance with same sign")
            quotient = abs(value / significance)
            if function_name == "CEILING":
                rounded = math.ceil(quotient) * abs(significance)
            else:
                rounded = math.floor(quotient) * abs(significance)
            return rounded if value >= 0 else -rounded
        if function_name in {"CEILING.MATH", "FLOOR.MATH"}:
            if len(args) not in (1, 2, 3):
                raise ValueError(f"{function_name} requires one to three arguments")
            value = float(args[0])
            significance = float(args[1]) if len(args) >= 2 else 1.0
            mode = float(args[2]) if len(args) == 3 else 0.0
            if function_name == "CEILING.MATH":
                return ceiling_math(value, significance, mode)
            return floor_math(value, significance, mode)
        if function_name == "INT":
            if len(args) != 1:
                raise ValueError("INT requires one argument")
            return math.floor(float(args[0]))
        if function_name == "MOD":
            if len(args) != 2:
                raise ValueError("MOD requires two arguments")
            divisor = float(args[1])
            if divisor == 0:
                raise ZeroDivisionError("MOD divisor is zero")
            return float(args[0]) % divisor
        if function_name == "POWER":
            if len(args) != 2:
                raise ValueError("POWER requires two arguments")
            return math.pow(float(args[0]), float(args[1]))
        if function_name == "SQRT":
            if len(args) != 1:
                raise ValueError("SQRT requires one argument")
            value = float(args[0])
            if value < 0:
                raise ValueError("SQRT requires non-negative value")
            return math.sqrt(value)
        if function_name == "LN":
            if len(args) != 1:
                raise ValueError("LN requires one argument")
            value = float(args[0])
            if value <= 0:
                raise ValueError("LN requires positive value")
            return math.log(value)
        if function_name == "LOG":
            if len(args) not in (1, 2):
                raise ValueError("LOG requires one or two arguments")
            value = float(args[0])
            base = float(args[1]) if len(args) == 2 else 10.0
            if value <= 0 or base <= 0 or base == 1:
                raise ValueError("LOG requires positive value and valid base")
            return math.log(value, base)
        if function_name == "LOG10":
            if len(args) != 1:
                raise ValueError("LOG10 requires one argument")
            value = float(args[0])
            if value <= 0:
                raise ValueError("LOG10 requires positive value")
            return math.log10(value)
        if function_name == "EXP":
            if len(args) != 1:
                raise ValueError("EXP requires one argument")
            return math.exp(float(args[0]))
        if function_name == "STANDARDIZE":
            if len(args) != 3:
                raise ValueError("STANDARDIZE requires three arguments")
            standard_dev = float(args[2])
            if standard_dev <= 0:
                raise ValueError("STANDARDIZE requires positive standard deviation")
            return (float(args[0]) - float(args[1])) / standard_dev
        if function_name == "NORM.S.DIST":
            if len(args) != 2:
                raise ValueError("NORM.S.DIST requires two arguments")
            normal_dist = NormalDist()
            value = float(args[0])
            return normal_dist.cdf(value) if formula_bool_argument(args[1], function_name) else normal_dist.pdf(value)
        if function_name == "NORM.DIST":
            if len(args) != 4:
                raise ValueError("NORM.DIST requires four arguments")
            standard_dev = float(args[2])
            if standard_dev <= 0:
                raise ValueError("NORM.DIST requires positive standard deviation")
            normal_dist = NormalDist(mu=float(args[1]), sigma=standard_dev)
            value = float(args[0])
            return normal_dist.cdf(value) if formula_bool_argument(args[3], function_name) else normal_dist.pdf(value)
        if function_name == "NORM.S.INV":
            if len(args) != 1:
                raise ValueError("NORM.S.INV requires one argument")
            probability = float(args[0])
            if probability <= 0 or probability >= 1:
                raise ValueError("NORM.S.INV requires probability between 0 and 1")
            return NormalDist().inv_cdf(probability)
        if function_name == "NORM.INV":
            if len(args) != 3:
                raise ValueError("NORM.INV requires three arguments")
            probability = float(args[0])
            standard_dev = float(args[2])
            if probability <= 0 or probability >= 1 or standard_dev <= 0:
                raise ValueError("NORM.INV requires valid probability and positive standard deviation")
            return NormalDist(mu=float(args[1]), sigma=standard_dev).inv_cdf(probability)
        if function_name == "PI":
            if args:
                raise ValueError("PI requires no arguments")
            return math.pi
        if function_name in {"SIN", "COS", "TAN"}:
            if len(args) != 1:
                raise ValueError(f"{function_name} requires one argument")
            value = float(args[0])
            if function_name == "SIN":
                return math.sin(value)
            if function_name == "COS":
                return math.cos(value)
            return math.tan(value)
        if function_name in {"ASIN", "ACOS"}:
            if len(args) != 1:
                raise ValueError(f"{function_name} requires one argument")
            value = float(args[0])
            if value < -1 or value > 1:
                raise ValueError(f"{function_name} requires value between -1 and 1")
            return math.asin(value) if function_name == "ASIN" else math.acos(value)
        if function_name == "ATAN":
            if len(args) != 1:
                raise ValueError("ATAN requires one argument")
            return math.atan(float(args[0]))
        if function_name == "ATAN2":
            if len(args) != 2:
                raise ValueError("ATAN2 requires two arguments")
            x_value = float(args[0])
            y_value = float(args[1])
            if x_value == 0 and y_value == 0:
                raise ValueError("ATAN2 requires at least one non-zero coordinate")
            return math.atan2(y_value, x_value)
        if function_name in {"SINH", "COSH", "TANH"}:
            if len(args) != 1:
                raise ValueError(f"{function_name} requires one argument")
            value = float(args[0])
            if function_name == "SINH":
                return math.sinh(value)
            if function_name == "COSH":
                return math.cosh(value)
            return math.tanh(value)
        if function_name == "RADIANS":
            if len(args) != 1:
                raise ValueError("RADIANS requires one argument")
            return math.radians(float(args[0]))
        if function_name == "DEGREES":
            if len(args) != 1:
                raise ValueError("DEGREES requires one argument")
            return math.degrees(float(args[0]))
        if function_name == "FACT":
            if len(args) != 1:
                raise ValueError("FACT requires one argument")
            value = formula_nonnegative_int(args[0], function_name)
            return math.factorial(value)
        if function_name == "FACTDOUBLE":
            if len(args) != 1:
                raise ValueError("FACTDOUBLE requires one argument")
            value = formula_nonnegative_int(args[0], function_name)
            result = 1
            for number in range(value, 0, -2):
                result *= number
            return result
        if function_name in {"COMBIN", "PERMUT"}:
            if len(args) != 2:
                raise ValueError(f"{function_name} requires two arguments")
            total = formula_nonnegative_int(args[0], function_name)
            chosen = formula_nonnegative_int(args[1], function_name)
            if chosen > total:
                raise ValueError(f"{function_name} requires chosen count not greater than total")
            if function_name == "COMBIN":
                return math.comb(total, chosen)
            return math.factorial(total) // math.factorial(total - chosen)
        if function_name in {"GCD", "LCM"}:
            if not args:
                raise ValueError(f"{function_name} requires at least one argument")
            values = [formula_nonnegative_int(arg, function_name) for arg in args]
            if function_name == "GCD":
                return math.gcd(*values)
            return math.lcm(*values)
        if function_name == "QUOTIENT":
            if len(args) != 2:
                raise ValueError("QUOTIENT requires two arguments")
            denominator = float(args[1])
            if denominator == 0:
                raise ZeroDivisionError("QUOTIENT denominator is zero")
            return int(float(args[0]) / denominator)

        if function_name in {"AVERAGEA", "MINA", "MAXA"}:
            a_numbers = [number for arg in args if (number := to_formula_a_number(arg)) is not None]
            if not a_numbers:
                raise ValueError(f"{function_name} requires at least one value")
            if function_name == "AVERAGEA":
                return sum(a_numbers) / len(a_numbers)
            if function_name == "MINA":
                return min(a_numbers)
            return max(a_numbers)

        numbers = [float(arg) for arg in args if isinstance(arg, (int, float)) and not isinstance(arg, bool)]
        if function_name == "COUNT":
            return len(numbers)
        if not numbers:
            if function_name == "SUM":
                return 0.0
            raise ValueError(f"{function_name} requires numeric arguments")
        if function_name == "SUM":
            return sum(numbers)
        if function_name == "SUMSQ":
            return sum(number * number for number in numbers)
        if function_name in {"AVEDEV", "DEVSQ"}:
            mean = sum(numbers) / len(numbers)
            if function_name == "AVEDEV":
                return sum(abs(number - mean) for number in numbers) / len(numbers)
            return sum((number - mean) ** 2 for number in numbers)
        if function_name in {"GEOMEAN", "HARMEAN"}:
            if any(number <= 0 for number in numbers):
                raise ValueError(f"{function_name} requires positive numeric arguments")
            if function_name == "GEOMEAN":
                return math.prod(numbers) ** (1 / len(numbers))
            return len(numbers) / sum(1 / number for number in numbers)
        if function_name == "AVERAGE":
            return sum(numbers) / len(numbers)
        if function_name == "MIN":
            return min(numbers)
        if function_name == "MAX":
            return max(numbers)
        if function_name == "PRODUCT":
            result = 1.0
            for number in numbers:
                result *= number
            return result
        if function_name == "MEDIAN":
            ordered = sorted(numbers)
            midpoint = len(ordered) // 2
            if len(ordered) % 2:
                return ordered[midpoint]
            return (ordered[midpoint - 1] + ordered[midpoint]) / 2
        if function_name in {"MODE", "MODE.SNGL"}:
            mode_result = mode_single(numbers)
            if mode_result is None:
                raise ValueError(f"{function_name} requires at least one repeated numeric argument")
            return mode_result
        if function_name == "TRIMMEAN":
            if len(args) < 2:
                raise ValueError("TRIMMEAN requires data and percent arguments")
            trim_result = trimmean(numbers[:-1], float(args[-1]))
            if trim_result is None:
                raise ValueError("TRIMMEAN requires valid numeric data and percent")
            return trim_result
        if function_name in {"SKEW", "SKEW.P"}:
            skew_result = skew_population(numbers) if function_name == "SKEW.P" else skew_sample(numbers)
            if skew_result is None:
                raise ValueError(f"{function_name} requires enough varied numeric arguments")
            return skew_result
        if function_name == "KURT":
            kurt_result = kurt_sample(numbers)
            if kurt_result is None:
                raise ValueError("KURT requires at least four varied numeric arguments")
            return kurt_result
        if function_name in {"STDEV.P", "STDEV.S", "VAR.P", "VAR.S"}:
            is_sample = function_name.endswith(".S")
            if is_sample and len(numbers) < 2:
                raise ValueError(f"{function_name} requires at least two numeric arguments")
            mean = sum(numbers) / len(numbers)
            denominator = len(numbers) - 1 if is_sample else len(numbers)
            variance = sum((number - mean) ** 2 for number in numbers) / denominator
            if function_name.startswith("VAR."):
                return variance
            return math.sqrt(variance)
    raise ValueError("unsupported arithmetic expression")
