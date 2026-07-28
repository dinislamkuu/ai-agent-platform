from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.agent.enums import AgentRunStatus
from app.agent.graph import AgentGraphRunner
from app.agent.nodes.execute_tool import execute_tool_calls
from app.agent.nodes.generate_answer import generate_answer
from app.agent.nodes.validate_result import validate_result
from app.agent.state import AgentState
from app.agent.transitions import request_cancel
from app.db.base import Base
from app.integrations.embeddings import FakeEmbeddingClient
from app.services.knowledge_indexer import KnowledgeIndexer
from app.tools.base import BaseTool, ToolExecutionContext
from app.tools.registry import ToolRegistry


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
    assert result.current_step == 6
    assert result.plan == ["подготовить прямой ответ"]
    assert result.final_answer is not None


async def test_graph_does_not_spend_user_step_limit_on_internal_nodes() -> None:
    result = await AgentGraphRunner().run(make_state(max_steps=1))

    assert result.status == AgentRunStatus.SUCCEEDED
    assert result.current_step == 6


async def test_graph_turns_cancel_request_into_cancelled_terminal() -> None:
    cancelled = request_cancel(make_state(status=AgentRunStatus.RUNNING))

    result = await AgentGraphRunner().run(cancelled)

    assert result.status == AgentRunStatus.CANCELLED


async def test_graph_executes_calculator_tool() -> None:
    result = await AgentGraphRunner().run(make_state(user_query="Посчитай 2 + 5"))

    assert result.status == AgentRunStatus.SUCCEEDED
    assert result.tool_calls[0].tool_name == "calculator"
    assert result.final_answer == "Результат вычисления: 7."


async def test_graph_executes_knowledge_search_tool(tmp_path: Path) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    knowledge_dir = tmp_path / "knowledge"
    knowledge_dir.mkdir()
    (knowledge_dir / "rate-limit.md").write_text(
        "# Rate limiting\n\nUse HTTP 429 with Retry-After.",
        encoding="utf-8",
    )
    async with session_factory() as session:
        embedding_client = FakeEmbeddingClient()
        await KnowledgeIndexer(session=session, embedding_client=embedding_client).index_directory(
            knowledge_dir
        )
        state = make_state(
            user_query="Найди в базе знаний информацию о rate limiting",
        )
        result = await AgentGraphRunner(
            tool_context=ToolExecutionContext(
                run_id=str(state.run_id),
                owner_id=str(state.owner_id),
                db_session=session,
                embedding_client=embedding_client,
            )
        ).run(state)
    await engine.dispose()

    assert result.status == AgentRunStatus.SUCCEEDED
    assert result.tool_calls[0].tool_name == "knowledge_search"
    assert result.final_answer is not None
    assert "rate-limit.md" in result.final_answer


class EmptyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RetryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool


class FlakyTool(BaseTool[EmptyArgs, RetryResult]):
    name = "flaky"
    description = "Возвращает retryable ошибку один раз, затем успешный результат."
    args_model = EmptyArgs
    result_model = RetryResult

    def __init__(self) -> None:
        self.calls = 0

    async def execute(self, arguments: EmptyArgs, context: ToolExecutionContext) -> RetryResult:
        from app.tools.base import ToolExecutionError

        self.calls += 1
        if self.calls == 1:
            raise ToolExecutionError("temporary", code="temporary", retryable=True)
        return RetryResult(ok=True)


async def test_graph_retries_retryable_tool_call() -> None:
    async def seed_flaky_call(state: AgentState) -> AgentState:
        from app.agent.state import ToolCall
        from app.agent.transitions import complete_node_step

        return complete_node_step(
            state.model_copy(update={"tool_calls": [ToolCall(tool_name="flaky", arguments={})]})
        )

    flaky = FlakyTool()
    result = await AgentGraphRunner(
        nodes=[
            seed_flaky_call,
            lambda state: execute_tool_calls(
                state,
                registry=ToolRegistry([flaky]),
                context=ToolExecutionContext(
                    run_id=str(state.run_id), owner_id=str(state.owner_id)
                ),
            ),
            validate_result,
            generate_answer,
        ]
    ).run(make_state())

    assert result.status == AgentRunStatus.SUCCEEDED
    assert flaky.calls == 2
    assert result.tool_calls[0].attempt == 2
