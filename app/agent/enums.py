"""Статусы agent run, которые сохраняются в PostgreSQL.

Enum живёт вне ORM-моделей, потому что state machine и API-схемы будут
использовать тот же контракт без зависимости от SQLAlchemy.
"""

from enum import StrEnum


class AgentRunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCEL_REQUESTED = "cancel_requested"
    CANCELLED = "cancelled"
    STEP_LIMIT_EXCEEDED = "step_limit_exceeded"
    BUDGET_EXCEEDED = "budget_exceeded"
