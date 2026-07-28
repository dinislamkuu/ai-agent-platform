"""Явные переходы состояния agent run.

Переходы вынесены из graph runner, чтобы тестировать правила отдельно от
конкретных узлов. Это снижает риск, что новый node тихо обойдёт cancellation,
step limit или terminal-state инварианты.
"""

from dataclasses import dataclass
from decimal import Decimal

from app.agent.enums import AgentRunStatus
from app.agent.state import TERMINAL_STATUSES, AgentError, AgentState, utc_now


class StateTransitionError(ValueError):
    pass


ALLOWED_STATUS_TRANSITIONS: dict[AgentRunStatus, frozenset[AgentRunStatus]] = {
    AgentRunStatus.QUEUED: frozenset({AgentRunStatus.RUNNING, AgentRunStatus.CANCEL_REQUESTED}),
    AgentRunStatus.RUNNING: frozenset(
        {
            AgentRunStatus.SUCCEEDED,
            AgentRunStatus.FAILED,
            AgentRunStatus.CANCEL_REQUESTED,
            AgentRunStatus.CANCELLED,
            AgentRunStatus.STEP_LIMIT_EXCEEDED,
            AgentRunStatus.BUDGET_EXCEEDED,
        }
    ),
    AgentRunStatus.CANCEL_REQUESTED: frozenset({AgentRunStatus.CANCELLED}),
    AgentRunStatus.SUCCEEDED: frozenset(),
    AgentRunStatus.FAILED: frozenset(),
    AgentRunStatus.CANCELLED: frozenset(),
    AgentRunStatus.STEP_LIMIT_EXCEEDED: frozenset(),
    AgentRunStatus.BUDGET_EXCEEDED: frozenset(),
}


@dataclass(frozen=True)
class TokenUsageDelta:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: Decimal = Decimal("0")


def transition_status(state: AgentState, next_status: AgentRunStatus) -> AgentState:
    if state.status in TERMINAL_STATUSES:
        raise StateTransitionError("terminal run cannot change status")
    if next_status not in ALLOWED_STATUS_TRANSITIONS[state.status]:
        raise StateTransitionError(f"invalid status transition: {state.status} -> {next_status}")
    return state.model_copy(update={"status": next_status, "updated_at": utc_now()})


def start_run(state: AgentState) -> AgentState:
    return transition_status(state, AgentRunStatus.RUNNING)


def request_cancel(state: AgentState) -> AgentState:
    if state.is_terminal:
        return state
    if state.status == AgentRunStatus.CANCEL_REQUESTED:
        return state
    return transition_status(state, AgentRunStatus.CANCEL_REQUESTED)


def cancel_run(state: AgentState) -> AgentState:
    return transition_status(state, AgentRunStatus.CANCELLED)


def fail_run(state: AgentState, error: AgentError) -> AgentState:
    failed = transition_status(state, AgentRunStatus.FAILED)
    return failed.model_copy(update={"last_error": error, "updated_at": utc_now()})


def complete_run(state: AgentState, final_answer: str) -> AgentState:
    if not final_answer.strip():
        raise StateTransitionError("final_answer must not be blank")
    updated = state.model_copy(update={"final_answer": final_answer, "updated_at": utc_now()})
    return transition_status(updated, AgentRunStatus.SUCCEEDED)


def mark_step_limit_exceeded(state: AgentState) -> AgentState:
    return transition_status(state, AgentRunStatus.STEP_LIMIT_EXCEEDED)


def mark_budget_exceeded(state: AgentState) -> AgentState:
    return transition_status(state, AgentRunStatus.BUDGET_EXCEEDED)


def complete_node_step(state: AgentState) -> AgentState:
    if state.current_step >= state.max_steps:
        return mark_step_limit_exceeded(state)
    return state.model_copy(
        update={"current_step": state.current_step + 1, "updated_at": utc_now()}
    )


def apply_usage_delta(state: AgentState, usage: TokenUsageDelta) -> AgentState:
    if usage.prompt_tokens < 0 or usage.completion_tokens < 0 or usage.estimated_cost_usd < 0:
        raise StateTransitionError("usage counters cannot decrease")

    next_cost = state.estimated_cost_usd + usage.estimated_cost_usd
    if state.max_cost_usd is not None and next_cost > state.max_cost_usd:
        return mark_budget_exceeded(state)

    return state.model_copy(
        update={
            "used_prompt_tokens": state.used_prompt_tokens + usage.prompt_tokens,
            "used_completion_tokens": state.used_completion_tokens + usage.completion_tokens,
            "estimated_cost_usd": next_cost,
            "updated_at": utc_now(),
        }
    )


def assert_can_start_tool_call(state: AgentState) -> None:
    if state.status == AgentRunStatus.CANCEL_REQUESTED:
        raise StateTransitionError("cannot start a tool call after cancellation was requested")
    if state.is_terminal:
        raise StateTransitionError("cannot start a tool call for a terminal run")
    if state.current_step >= state.max_steps:
        raise StateTransitionError("cannot start a tool call after step limit")
