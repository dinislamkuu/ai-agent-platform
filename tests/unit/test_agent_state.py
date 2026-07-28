from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.agent.enums import AgentRunStatus, ToolCallStatus
from app.agent.state import AgentState, ToolCall


def make_state(**overrides: object) -> AgentState:
    values: dict[str, object] = {
        "run_id": uuid4(),
        "owner_id": uuid4(),
        "user_query": "Сделай краткое техническое резюме",
    }
    values.update(overrides)
    return AgentState.model_validate(values)


def test_state_defaults_are_safe_for_new_run() -> None:
    state = make_state()

    assert state.status == AgentRunStatus.QUEUED
    assert state.current_step == 0
    assert state.max_steps == 6
    assert state.estimated_cost_usd == Decimal("0")


def test_state_rejects_invalid_step_limits() -> None:
    with pytest.raises(ValidationError):
        make_state(max_steps=11)


def test_succeeded_state_requires_final_answer() -> None:
    with pytest.raises(ValidationError):
        make_state(status=AgentRunStatus.SUCCEEDED)


def test_terminal_state_cannot_have_running_tool_call() -> None:
    with pytest.raises(ValidationError):
        make_state(
            status=AgentRunStatus.FAILED,
            tool_calls=[
                ToolCall(
                    tool_name="calculator",
                    arguments={"expression": "2 + 2"},
                    status=ToolCallStatus.RUNNING,
                )
            ],
        )
