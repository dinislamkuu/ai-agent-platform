"""Repository для состояния, событий и checkpoint agent run.

Репозиторий не открывает транзакции сам. Вызывающий сервис решает, где граница
business operation: например, создание run и публикация job позже должны быть
согласованы на уровне service layer.
"""

import hashlib
import json
from collections.abc import Sequence
from decimal import Decimal
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID, uuid4

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.enums import AgentRunStatus
from app.core.redaction import redact_json
from app.db.models.agent_run import AgentCheckpoint, AgentEvent, AgentRun, JsonDict

if TYPE_CHECKING:
    from app.agent.state import AgentState


class AgentRunRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_run(
        self,
        *,
        owner_id: UUID,
        user_query: str,
        max_steps: int,
        max_cost_usd: Decimal | None,
        run_id: UUID | None = None,
    ) -> AgentRun:
        run = AgentRun(
            id=run_id or uuid4(),
            owner_id=owner_id,
            user_query=user_query,
            status=AgentRunStatus.QUEUED.value,
            plan=[],
            max_steps=max_steps,
            max_cost_usd=max_cost_usd,
            estimated_cost_usd=Decimal("0"),
        )
        self._session.add(run)
        await self._session.flush()
        return run

    async def get_by_id(self, run_id: UUID) -> AgentRun | None:
        return await self._session.get(AgentRun, run_id)

    async def get_owned(self, *, run_id: UUID, owner_id: UUID) -> AgentRun | None:
        statement = select(AgentRun).where(AgentRun.id == run_id, AgentRun.owner_id == owner_id)
        return cast(AgentRun | None, await self._session.scalar(statement))

    async def list_by_statuses(self, statuses: Sequence[AgentRunStatus]) -> Sequence[AgentRun]:
        statement = (
            select(AgentRun)
            .where(AgentRun.status.in_([status.value for status in statuses]))
            .order_by(AgentRun.created_at.asc())
        )
        return (await self._session.scalars(statement)).all()

    async def persist_state(self, state: "AgentState") -> AgentRun:
        from app.agent.state import AgentState

        state = AgentState.model_validate(state)
        run = await self.get_by_id(state.run_id)
        if run is None:
            raise ValueError("agent run does not exist")
        run.status = state.status.value
        run.plan = state.plan
        run.current_step = state.current_step
        run.used_prompt_tokens = state.used_prompt_tokens
        run.used_completion_tokens = state.used_completion_tokens
        run.estimated_cost_usd = state.estimated_cost_usd
        run.final_answer = {"text": state.final_answer} if state.final_answer is not None else None
        run.last_error = state.last_error.model_dump(mode="json") if state.last_error else None
        await self._session.flush()
        return run

    async def append_event(
        self,
        *,
        run_id: UUID,
        event_type: str,
        data: JsonDict | None = None,
    ) -> AgentEvent:
        sequence = await self._next_event_sequence(run_id)
        event = AgentEvent(
            run_id=run_id,
            sequence=sequence,
            event_type=event_type,
            data=cast(JsonDict, redact_json(data or {})),
        )
        self._session.add(event)
        await self._session.flush()
        return event

    async def list_events(
        self,
        *,
        run_id: UUID,
        after_sequence: int = 0,
        limit: int = 100,
    ) -> Sequence[AgentEvent]:
        statement = (
            select(AgentEvent)
            .where(AgentEvent.run_id == run_id, AgentEvent.sequence > after_sequence)
            .order_by(AgentEvent.sequence.asc())
            .limit(limit)
        )
        return (await self._session.scalars(statement)).all()

    async def save_checkpoint(
        self,
        *,
        run_id: UUID,
        step: int,
        node_name: str,
        state: JsonDict,
    ) -> AgentCheckpoint:
        checkpoint = AgentCheckpoint(
            run_id=run_id,
            step=step,
            node_name=node_name,
            state=state,
            state_checksum=self._state_checksum(state),
        )
        self._session.add(checkpoint)
        await self._session.flush()
        return checkpoint

    async def get_latest_checkpoint(self, run_id: UUID) -> AgentCheckpoint | None:
        statement: Select[tuple[AgentCheckpoint]] = (
            select(AgentCheckpoint)
            .where(AgentCheckpoint.run_id == run_id)
            .order_by(AgentCheckpoint.step.desc(), AgentCheckpoint.id.desc())
            .limit(1)
        )
        return cast(AgentCheckpoint | None, await self._session.scalar(statement))

    async def _next_event_sequence(self, run_id: UUID) -> int:
        current = await self._session.scalar(
            select(func.max(AgentEvent.sequence)).where(AgentEvent.run_id == run_id)
        )
        return int(current or 0) + 1

    def _state_checksum(self, state: dict[str, Any]) -> str:
        encoded = json.dumps(state, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
