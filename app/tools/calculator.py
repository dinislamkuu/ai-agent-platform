"""Безопасный арифметический calculator tool.

Инструмент разбирает выражение через AST и вычисляет только разрешённые узлы.
`eval` не используется: пользовательский ввод никогда не становится Python-кодом.
"""

import ast
import operator
from collections.abc import Callable

from pydantic import BaseModel, ConfigDict, Field

from app.tools.base import BaseTool, ToolExecutionContext, ToolPolicyError

MAX_AST_NODES = 80
MAX_AST_DEPTH = 12
MAX_ABSOLUTE_RESULT = 10**12
MAX_EXPONENT_ABS = 12


class CalculatorArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expression: str = Field(min_length=1, max_length=500)


class CalculatorResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expression: str
    result: int | float


class CalculatorTool(BaseTool[CalculatorArguments, CalculatorResult]):
    name = "calculator"
    version = "1"
    description = "Safely evaluates arithmetic expressions using a restricted Python AST."
    args_model = CalculatorArguments
    result_model = CalculatorResult
    timeout_seconds = 1.0
    cost_units = 1

    async def execute(
        self,
        arguments: CalculatorArguments,
        context: ToolExecutionContext,
    ) -> CalculatorResult:
        del context
        try:
            tree = ast.parse(arguments.expression, mode="eval")
        except SyntaxError as exc:
            raise CalculatorPolicyError("expression is not valid arithmetic syntax") from exc
        _validate_tree_shape(tree)
        result = _evaluate(tree.body)
        _ensure_result_in_range(result)
        return CalculatorResult(expression=arguments.expression, result=result)


class CalculatorPolicyError(ToolPolicyError):
    code = "calculator_policy_violation"


class CalculatorDivisionByZeroError(ToolPolicyError):
    code = "division_by_zero"


ALLOWED_BIN_OPS: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

ALLOWED_UNARY_OPS: dict[type[ast.unaryop], Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _validate_tree_shape(tree: ast.AST) -> None:
    nodes = list(ast.walk(tree))
    if len(nodes) > MAX_AST_NODES:
        raise CalculatorPolicyError("expression is too complex")
    if _depth(tree) > MAX_AST_DEPTH:
        raise CalculatorPolicyError("expression is too deeply nested")
    for node in nodes:
        if not isinstance(
            node,
            (
                ast.Expression,
                ast.BinOp,
                ast.UnaryOp,
                ast.Constant,
                ast.Add,
                ast.Sub,
                ast.Mult,
                ast.Div,
                ast.FloorDiv,
                ast.Mod,
                ast.Pow,
                ast.UAdd,
                ast.USub,
                ast.Load,
            ),
        ):
            raise CalculatorPolicyError(f"disallowed expression element: {type(node).__name__}")


def _depth(node: ast.AST) -> int:
    children = list(ast.iter_child_nodes(node))
    if not children:
        return 1
    return 1 + max(_depth(child) for child in children)


def _evaluate(node: ast.AST) -> int | float:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, int | float):
            raise CalculatorPolicyError("only numeric literals are allowed")
        return node.value

    if isinstance(node, ast.UnaryOp):
        unary_operation = ALLOWED_UNARY_OPS.get(type(node.op))
        if unary_operation is None:
            raise CalculatorPolicyError("unary operator is not allowed")
        result = unary_operation(_to_float(_evaluate(node.operand)))
        return _normalize_number(result)

    if isinstance(node, ast.BinOp):
        binary_operation = ALLOWED_BIN_OPS.get(type(node.op))
        if binary_operation is None:
            raise CalculatorPolicyError("binary operator is not allowed")

        left = _evaluate(node.left)
        right = _evaluate(node.right)
        if isinstance(node.op, ast.Pow) and abs(_to_float(right)) > MAX_EXPONENT_ABS:
            raise CalculatorPolicyError("exponent is too large")
        if isinstance(node.op, ast.Div | ast.FloorDiv | ast.Mod) and right == 0:
            raise CalculatorDivisionByZeroError("division by zero")

        result = binary_operation(_to_float(left), _to_float(right))
        normalized = _normalize_number(result)
        _ensure_result_in_range(normalized)
        return normalized

    raise CalculatorPolicyError(f"disallowed expression element: {type(node).__name__}")


def _to_float(value: int | float) -> float:
    return float(value)


def _normalize_number(value: float) -> int | float:
    if value.is_integer():
        return int(value)
    return value


def _ensure_result_in_range(value: int | float) -> None:
    if abs(value) > MAX_ABSOLUTE_RESULT:
        raise CalculatorPolicyError("result is too large")
