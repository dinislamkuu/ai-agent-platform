"""Проверки остановки перед дорогими действиями.

Эти функции будут вызываться перед LLM и tool call. Сейчас они нужны graph
skeleton, а в следующих этапах тот же контракт защитит budget/cancellation
перед внешними вызовами.
"""

from app.agent.enums import AgentRunStatus
from app.agent.state import AgentState


def should_stop_before_node(state: AgentState) -> AgentRunStatus | None:
    if state.is_terminal:
        return state.status
    if state.status == AgentRunStatus.CANCEL_REQUESTED:
        return AgentRunStatus.CANCELLED
    if state.current_step >= state.max_steps:
        return AgentRunStatus.STEP_LIMIT_EXCEEDED
    if state.max_cost_usd is not None and state.estimated_cost_usd > state.max_cost_usd:
        return AgentRunStatus.BUDGET_EXCEEDED
    return None
