"""Validates tool results before final answer generation."""

from app.agent.enums import AgentMessageRole, ContentTrustLevel, ToolCallStatus
from app.agent.state import AgentError, AgentMessage, AgentState
from app.agent.transitions import complete_node_step, fail_run


async def validate_result(state: AgentState) -> AgentState:
    failed = [
        tool_call for tool_call in state.tool_calls if tool_call.status == ToolCallStatus.FAILED
    ]
    if failed:
        error_code = failed[0].error_code or "tool_failed"
        return fail_run(
            state,
            AgentError(
                code=error_code,
                message="tool result validation failed",
                retryable=failed[0].retryable,
            ),
        )

    messages = list(state.messages)
    for tool_call in state.tool_calls:
        if tool_call.status == ToolCallStatus.SUCCEEDED and tool_call.result is not None:
            messages.append(
                AgentMessage(
                    role=AgentMessageRole.TOOL,
                    trust_level=ContentTrustLevel.TOOL_RESULT,
                    content={"tool_name": tool_call.tool_name, "result": tool_call.result},
                )
            )
    return complete_node_step(state.model_copy(update={"messages": messages}))
