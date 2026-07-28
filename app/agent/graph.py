"""Минимальный async graph runner для собственной state machine.

Graph пока исполняет deterministic path без tools. Важная часть этапа 3 не
интеллект узлов, а то, что каждый шаг проходит через общие stopping rules и
явные terminal transitions.
"""

from collections.abc import Awaitable, Callable

from app.agent.enums import AgentRunStatus
from app.agent.nodes import classify_request, create_plan, generate_answer
from app.agent.nodes.choose_tool import choose_tool
from app.agent.nodes.execute_tool import execute_tool_calls
from app.agent.nodes.validate_result import validate_result
from app.agent.policies.stopping import should_stop_before_node
from app.agent.state import AgentState
from app.agent.transitions import (
    cancel_run,
    mark_budget_exceeded,
    mark_step_limit_exceeded,
    start_run,
)
from app.tools.base import ToolExecutionContext
from app.tools.registry import ToolRegistry, create_default_registry

AgentNode = Callable[[AgentState], Awaitable[AgentState]]


class AgentGraphRunner:
    def __init__(
        self,
        nodes: list[AgentNode] | None = None,
        *,
        tool_registry: ToolRegistry | None = None,
        tool_context: ToolExecutionContext | None = None,
    ) -> None:
        registry = tool_registry or create_default_registry()
        self._nodes = nodes or [
            classify_request,
            create_plan,
            choose_tool,
            lambda state: execute_tool_calls(
                state,
                registry=registry,
                context=tool_context
                or ToolExecutionContext(run_id=str(state.run_id), owner_id=str(state.owner_id)),
            ),
            validate_result,
            generate_answer,
        ]

    async def run(self, state: AgentState) -> AgentState:
        current = start_run(state) if state.status == AgentRunStatus.QUEUED else state

        start_index = min(current.current_step, len(self._nodes))
        for node in self._nodes[start_index:]:
            stop_status = should_stop_before_node(current)
            if stop_status == AgentRunStatus.CANCELLED:
                return cancel_run(current)
            if stop_status == AgentRunStatus.STEP_LIMIT_EXCEEDED:
                return mark_step_limit_exceeded(current)
            if stop_status == AgentRunStatus.BUDGET_EXCEEDED:
                return mark_budget_exceeded(current)
            if stop_status is not None:
                return current

            current = await node(current)
            if current.is_terminal:
                return current

        return current
