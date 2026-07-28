"""Executes pending allowlisted tool calls."""

from app.agent.enums import ToolCallStatus
from app.agent.state import AgentState, ToolCall, utc_now
from app.agent.transitions import complete_node_step
from app.core.metrics import TOOL_CALLS_TOTAL
from app.tools.base import ToolExecutionContext
from app.tools.registry import ToolRegistry

MAX_TOOL_ATTEMPTS = 2


async def execute_tool_calls(
    state: AgentState,
    *,
    registry: ToolRegistry,
    context: ToolExecutionContext,
) -> AgentState:
    updated_calls: list[ToolCall] = []
    for tool_call in state.tool_calls:
        if tool_call.status != ToolCallStatus.PENDING:
            updated_calls.append(tool_call)
            continue
        updated_calls.append(await _execute_one(tool_call, registry=registry, context=context))
    return complete_node_step(state.model_copy(update={"tool_calls": updated_calls}))


async def _execute_one(
    tool_call: ToolCall,
    *,
    registry: ToolRegistry,
    context: ToolExecutionContext,
) -> ToolCall:
    current = tool_call.model_copy(update={"status": ToolCallStatus.RUNNING})
    result = await registry.execute(
        tool_name=current.tool_name,
        arguments=current.arguments,
        context=context,
    )
    if result.success:
        TOOL_CALLS_TOTAL.labels(tool_name=current.tool_name, status="succeeded").inc()
        return current.model_copy(
            update={
                "status": ToolCallStatus.SUCCEEDED,
                "result": result.model_dump(mode="json"),
                "retryable": False,
                "finished_at": utc_now(),
            }
        )
    if result.retryable and current.attempt < MAX_TOOL_ATTEMPTS:
        retry_call = current.model_copy(update={"attempt": current.attempt + 1})
        return await _execute_one(retry_call, registry=registry, context=context)
    TOOL_CALLS_TOTAL.labels(tool_name=current.tool_name, status="failed").inc()
    return current.model_copy(
        update={
            "status": ToolCallStatus.FAILED,
            "result": result.model_dump(mode="json"),
            "error_code": result.error_code,
            "retryable": result.retryable,
            "finished_at": utc_now(),
        }
    )
