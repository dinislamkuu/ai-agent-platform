"""Исполняет один agent run и синхронизирует state с БД.

Worker вызывает этот service после получения lock. Service идемпотентен для
terminal runs: повторная доставка Redis Stream message не запускает graph ещё
раз и не создаёт второй execution.
"""

from uuid import UUID

from app.agent.graph import AgentGraphRunner
from app.agent.state import AgentState
from app.core.metrics import AGENT_RUNS_TOTAL
from app.db.models import AgentRun
from app.db.repositories.agent_runs import AgentRunRepository


class AgentRunExecutor:
    def __init__(
        self,
        *,
        repository: AgentRunRepository,
        graph_runner: AgentGraphRunner | None = None,
    ) -> None:
        self._repository = repository
        self._graph_runner = graph_runner or AgentGraphRunner()

    async def execute(self, run_id: UUID) -> AgentState | None:
        run = await self._repository.get_by_id(run_id)
        if run is None:
            return None

        latest_checkpoint = await self._repository.get_latest_checkpoint(run_id)
        state = (
            AgentState.model_validate(latest_checkpoint.state)
            if latest_checkpoint is not None
            else _state_from_run(run)
        )
        if state.is_terminal:
            return state

        await self._repository.append_event(run_id=run_id, event_type="worker.run_started")
        final_state = await self._graph_runner.run(state)
        await self._repository.persist_state(final_state)
        await self._repository.save_checkpoint(
            run_id=run_id,
            step=final_state.current_step,
            node_name="worker",
            state=final_state.model_dump(mode="json"),
        )
        await self._repository.append_event(
            run_id=run_id,
            event_type="worker.run_finished",
            data={"status": final_state.status.value},
        )
        AGENT_RUNS_TOTAL.labels(status=final_state.status.value).inc()
        return final_state


def _state_from_run(run: AgentRun) -> AgentState:
    final_answer = None
    if isinstance(run.final_answer, dict):
        value = run.final_answer.get("text")
        final_answer = str(value) if value is not None else None
    return AgentState(
        run_id=run.id,
        owner_id=run.owner_id,
        user_query=run.user_query,
        plan=[str(item) for item in run.plan],
        current_step=run.current_step,
        max_steps=run.max_steps,
        used_prompt_tokens=run.used_prompt_tokens,
        used_completion_tokens=run.used_completion_tokens,
        estimated_cost_usd=run.estimated_cost_usd,
        max_cost_usd=run.max_cost_usd,
        final_answer=final_answer,
        status=run.status,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )
