from decimal import Decimal
from uuid import uuid4

import pytest

from app.agent.enums import AgentRunStatus
from app.agent.state import AgentError, AgentState
from app.agent.transitions import (
    StateTransitionError,
    TokenUsageDelta,
    apply_usage_delta,
    assert_can_start_tool_call,
    complete_node_step,
    complete_run,
    fail_run,
    request_cancel,
    start_run,
    transition_status,
)


def make_state(**overrides: object) -> AgentState:
    values: dict[str, object] = {
        "run_id": uuid4(),
        "owner_id": uuid4(),
        "user_query": "Проверить переходы",
    }
    values.update(overrides)
    return AgentState.model_validate(values)


def test_valid_start_transition() -> None:
    state = start_run(make_state())

    assert state.status == AgentRunStatus.RUNNING


def test_invalid_transition_is_rejected() -> None:
    with pytest.raises(StateTransitionError):
        transition_status(make_state(), AgentRunStatus.SUCCEEDED)


def test_terminal_state_cannot_return_to_running() -> None:
    state = make_state(status=AgentRunStatus.SUCCEEDED, final_answer="Готово")

    with pytest.raises(StateTransitionError):
        transition_status(state, AgentRunStatus.RUNNING)


def test_complete_run_sets_answer_and_terminal_status() -> None:
    state = complete_run(start_run(make_state()), "Готово")

    assert state.status == AgentRunStatus.SUCCEEDED
    assert state.final_answer == "Готово"


def test_fail_run_stores_typed_error() -> None:
    state = fail_run(
        start_run(make_state()),
        AgentError(code="provider_error", message="Provider failed", retryable=False),
    )

    assert state.status == AgentRunStatus.FAILED
    assert state.last_error is not None
    assert state.last_error.code == "provider_error"


def test_complete_node_step_advances_resume_index() -> None:
    state = start_run(make_state(current_step=1, max_steps=1))

    next_state = complete_node_step(state)

    assert next_state.status == AgentRunStatus.RUNNING
    assert next_state.current_step == 2


def test_cancel_requested_blocks_new_tool_call() -> None:
    state = request_cancel(start_run(make_state()))

    with pytest.raises(StateTransitionError):
        assert_can_start_tool_call(state)


def test_usage_counters_only_increase() -> None:
    state = apply_usage_delta(
        start_run(make_state()),
        TokenUsageDelta(
            prompt_tokens=10,
            completion_tokens=3,
            estimated_cost_usd=Decimal("0.001"),
        ),
    )

    assert state.used_prompt_tokens == 10
    assert state.used_completion_tokens == 3
    assert state.estimated_cost_usd == Decimal("0.001")


def test_negative_usage_delta_is_rejected() -> None:
    with pytest.raises(StateTransitionError):
        apply_usage_delta(start_run(make_state()), TokenUsageDelta(prompt_tokens=-1))


def test_budget_exceeded_becomes_terminal() -> None:
    state = apply_usage_delta(
        start_run(make_state(max_cost_usd=Decimal("0.01"))),
        TokenUsageDelta(estimated_cost_usd=Decimal("0.02")),
    )

    assert state.status == AgentRunStatus.BUDGET_EXCEEDED
