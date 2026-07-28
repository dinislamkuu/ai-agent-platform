from uuid import uuid4

from app.agent.enums import AgentRunStatus
from app.agent.graph import AgentGraphRunner
from app.agent.state import AgentState
from app.agent.transitions import request_cancel


def make_state(**overrides: object) -> AgentState:
    values: dict[str, object] = {
        "run_id": uuid4(),
        "owner_id": uuid4(),
        "user_query": "Ответь без инструментов",
    }
    values.update(overrides)
    return AgentState.model_validate(values)


async def test_graph_completes_placeholder_direct_answer_path() -> None:
    result = await AgentGraphRunner().run(make_state())

    assert result.status == AgentRunStatus.SUCCEEDED
    assert result.current_step == 3
    assert result.plan == ["подготовить прямой ответ"]
    assert result.final_answer is not None


async def test_graph_respects_step_limit_before_next_node() -> None:
    result = await AgentGraphRunner().run(make_state(max_steps=1))

    assert result.status == AgentRunStatus.STEP_LIMIT_EXCEEDED
    assert result.current_step == 1


async def test_graph_turns_cancel_request_into_cancelled_terminal() -> None:
    cancelled = request_cancel(make_state(status=AgentRunStatus.RUNNING))

    result = await AgentGraphRunner().run(cancelled)

    assert result.status == AgentRunStatus.CANCELLED
