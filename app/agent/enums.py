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


class AgentNodeName(StrEnum):
    CLASSIFY_REQUEST = "classify_request"
    CREATE_PLAN = "create_plan"
    CHOOSE_TOOL = "choose_tool"
    EXECUTE_TOOL = "execute_tool"
    VALIDATE_RESULT = "validate_result"
    GENERATE_ANSWER = "generate_answer"


class AgentMessageRole(StrEnum):
    SYSTEM = "system"
    DEVELOPER = "developer"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class ContentTrustLevel(StrEnum):
    SYSTEM = "system"
    DEVELOPER = "developer"
    USER = "user"
    TOOL_METADATA = "tool_metadata"
    TOOL_RESULT = "tool_result"
    RETRIEVED_DOCUMENT = "retrieved_document"


class ToolCallStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
