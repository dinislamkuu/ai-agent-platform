"""HTTP API for agent runs."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request, Response, status

from app.api.dependencies import (
    AuthPrincipalDep,
    DbSessionDep,
    RunQueueDep,
    enforce_rate_limit,
    require_scope,
)
from app.db.repositories.agent_runs import AgentRunRepository
from app.schemas.agent_runs import AgentEventResponse, AgentRunResponse, CreateAgentRunRequest
from app.worker.queue import AgentRunJob

router = APIRouter(prefix="/v1/agent/runs", tags=["agent-runs"])


@router.post("", response_model=AgentRunResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_agent_run(
    payload: CreateAgentRunRequest,
    request: Request,
    principal: AuthPrincipalDep,
    session: DbSessionDep,
    run_queue: RunQueueDep,
    response: Response,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> AgentRunResponse:
    require_scope(principal, "runs:create")
    await enforce_rate_limit(request, principal, "runs:create", response)
    repository = AgentRunRepository(session)
    if idempotency_key:
        cache_key = (principal.owner_id, idempotency_key)
        existing_run_id = request.app.state.idempotency_keys.get(cache_key)
        if existing_run_id is not None:
            existing = await repository.get_owned(
                run_id=existing_run_id, owner_id=principal.owner_id
            )
            if existing is not None:
                return AgentRunResponse(id=existing.id, status=existing.status)
    run = await repository.create_run(
        owner_id=principal.owner_id,
        user_query=payload.query,
        max_steps=payload.max_steps,
        max_cost_usd=payload.max_cost_usd,
    )
    await repository.append_event(run_id=run.id, event_type="api.run_created")
    await session.commit()
    await run_queue.enqueue(AgentRunJob(run_id=run.id))
    if idempotency_key:
        request.app.state.idempotency_keys[(principal.owner_id, idempotency_key)] = run.id
    return AgentRunResponse(id=run.id, status=run.status)


@router.get("/{run_id}/events", response_model=list[AgentEventResponse])
async def list_agent_run_events(
    run_id: UUID,
    request: Request,
    principal: AuthPrincipalDep,
    session: DbSessionDep,
    response: Response,
) -> list[AgentEventResponse]:
    require_scope(principal, "runs:read")
    await enforce_rate_limit(request, principal, "runs:read", response)
    repository = AgentRunRepository(session)
    run = await repository.get_owned(run_id=run_id, owner_id=principal.owner_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run not found")
    events = await repository.list_events(run_id=run_id)
    return [
        AgentEventResponse(sequence=event.sequence, event_type=event.event_type, data=event.data)
        for event in events
    ]
