"""ORM-модели состояния agent run.

Эти таблицы отделяют текущее состояние run от append-only событий и checkpoint.
Так API быстро читает статус из `agent_runs`, а worker может восстановиться по
последнему checkpoint без хранения скрытых рассуждений модели.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import JSON as SaJson
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.agent.enums import AgentRunStatus
from app.db.base import Base

JsonDict = dict[str, Any]
JsonList = list[Any]

json_type = SaJson().with_variant(JSONB, "postgresql")
bigint_type = BigInteger().with_variant(Integer, "sqlite")


class AgentRun(Base):
    __tablename__ = "agent_runs"
    __table_args__ = (
        CheckConstraint("current_step >= 0", name="ck_agent_runs_current_step_non_negative"),
        CheckConstraint("max_steps >= 1 AND max_steps <= 10", name="ck_agent_runs_max_steps_range"),
        CheckConstraint(
            "used_prompt_tokens >= 0 AND used_completion_tokens >= 0",
            name="ck_agent_runs_token_counters_non_negative",
        ),
        CheckConstraint("estimated_cost_usd >= 0", name="ck_agent_runs_cost_non_negative"),
        CheckConstraint(
            "final_answer IS NOT NULL OR status != 'succeeded'",
            name="ck_agent_runs_succeeded_has_answer",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(index=True, nullable=False)
    user_query: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(64), nullable=False, default=AgentRunStatus.QUEUED.value, index=True
    )
    plan: Mapped[JsonList] = mapped_column(json_type, nullable=False, default=list)
    current_step: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_steps: Mapped[int] = mapped_column(Integer, nullable=False)
    used_prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    used_completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0")
    )
    max_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    final_answer: Mapped[JsonDict | None] = mapped_column(json_type, nullable=True)
    last_error: Mapped[JsonDict | None] = mapped_column(json_type, nullable=True)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class AgentCheckpoint(Base):
    __tablename__ = "agent_checkpoints"

    id: Mapped[int] = mapped_column(bigint_type, primary_key=True, autoincrement=True)
    run_id: Mapped[UUID] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), index=True
    )
    step: Mapped[int] = mapped_column(Integer, nullable=False)
    node_name: Mapped[str] = mapped_column(String(120), nullable=False)
    state: Mapped[JsonDict] = mapped_column(json_type, nullable=False)
    state_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("step >= 0", name="ck_agent_checkpoints_step_non_negative"),
        UniqueConstraint("run_id", "step", "node_name", name="uq_agent_checkpoints_run_step_node"),
    )


class AgentEvent(Base):
    __tablename__ = "agent_events"

    id: Mapped[int] = mapped_column(bigint_type, primary_key=True, autoincrement=True)
    run_id: Mapped[UUID] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(120), nullable=False)
    data: Mapped[JsonDict] = mapped_column(json_type, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("sequence >= 1", name="ck_agent_events_sequence_positive"),
        UniqueConstraint("run_id", "sequence", name="uq_agent_events_run_sequence"),
    )


class AgentToolCall(Base):
    __tablename__ = "agent_tool_calls"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), index=True
    )
    step: Mapped[int] = mapped_column(Integer, nullable=False)
    tool_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    arguments: Mapped[JsonDict] = mapped_column(json_type, nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    result: Mapped[JsonDict | None] = mapped_column(json_type, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    retryable: Mapped[bool] = mapped_column(nullable=False, default=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("step >= 0", name="ck_agent_tool_calls_step_non_negative"),
        CheckConstraint("attempt >= 1", name="ck_agent_tool_calls_attempt_positive"),
        UniqueConstraint("run_id", "idempotency_key", name="uq_agent_tool_calls_run_idempotency"),
    )


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    source_path: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    tags: Mapped[JsonList] = mapped_column(json_type, nullable=False, default=list)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding: Mapped[JsonList] = mapped_column(json_type, nullable=False)
    metadata_: Mapped[JsonDict] = mapped_column("metadata", json_type, nullable=False, default=dict)
    quarantined: Mapped[bool] = mapped_column(nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("chunk_index >= 0", name="ck_knowledge_chunks_index_non_negative"),
        UniqueConstraint("document_id", "chunk_index", name="uq_knowledge_chunks_document_index"),
    )
