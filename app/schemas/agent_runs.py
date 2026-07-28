"""Pydantic schemas for agent run API."""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CreateAgentRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=8000)
    max_steps: int = Field(default=6, ge=1, le=10)
    max_cost_usd: Decimal | None = Field(default=None, gt=Decimal("0"))


class AgentRunResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    status: str


class AgentEventResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: int
    event_type: str
    data: dict[str, object]
