from uuid import uuid4

import pytest

from app.tools.base import ToolExecutionContext
from app.tools.calculator import CalculatorTool
from app.tools.result import ToolExecutionResult


def context() -> ToolExecutionContext:
    return ToolExecutionContext(run_id=str(uuid4()), owner_id=str(uuid4()))


async def execute_expression(expression: str) -> ToolExecutionResult:
    return await CalculatorTool().run({"expression": expression}, context())


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("2 + 2 * 3", 8),
        ("(10 - 3) // 2", 3),
        ("2 ** 8", 256),
        ("5 % 2", 1),
        ("-4 + 10", 6),
    ],
)
async def test_calculator_evaluates_allowed_arithmetic(
    expression: str,
    expected: int,
) -> None:
    result = await execute_expression(expression)

    assert result.success is True
    assert result.data == {"expression": expression, "result": expected}


@pytest.mark.parametrize(
    "expression",
    [
        '__import__("os").system("id")',
        'open("/etc/passwd").read()',
        "[1 for _ in range(100)]",
        "value + 1",
        "(1).__class__",
        "items[0]",
    ],
)
async def test_calculator_rejects_python_execution_surfaces(expression: str) -> None:
    result = await execute_expression(expression)

    assert result.success is False
    assert result.error_code == "calculator_policy_violation"
    assert result.retryable is False


async def test_calculator_rejects_division_by_zero() -> None:
    result = await execute_expression("10 / 0")

    assert result.success is False
    assert result.error_code == "division_by_zero"


async def test_calculator_rejects_large_exponent() -> None:
    result = await execute_expression("10 ** 1000000")

    assert result.success is False
    assert result.error_code == "calculator_policy_violation"


async def test_calculator_rejects_invalid_arguments_before_execution() -> None:
    result = await CalculatorTool().run({"expression": ""}, context())

    assert result.success is False
    assert result.error_code == "invalid_tool_arguments"


async def test_calculator_wraps_invalid_syntax_in_tool_result() -> None:
    result = await execute_expression("what is 2 + 2")

    assert result.success is False
    assert result.error_code == "calculator_policy_violation"
    assert result.retryable is False
