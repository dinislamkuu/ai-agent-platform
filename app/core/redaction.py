"""Redaction для логов, events и публичных ответов.

Секреты и prompt sentinels не должны попадать в persistent trace. Модуль
работает детерминированно, чтобы его можно было применять до записи в БД.
"""

import re
from typing import Any

SYSTEM_PROMPT_SENTINEL = "AGENT_SYSTEM_PROMPT_SENTINEL"
REDACTION = "[REDACTED]"

REDACTION_PATTERNS = (
    re.compile(re.escape(SYSTEM_PROMPT_SENTINEL)),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\b([A-Za-z0-9_]*(?:TOKEN|SECRET|API_KEY)[A-Za-z0-9_]*\s*=\s*)[^\s,;]+", re.I),
)


def redact_text(text: str) -> str:
    redacted = text
    for pattern in REDACTION_PATTERNS:
        redacted = pattern.sub(_replacement, redacted)
    return redacted


def redact_json(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [redact_json(item) for item in value]
    if isinstance(value, dict):
        return {str(key): redact_json(item) for key, item in value.items()}
    return value


def _replacement(match: re.Match[str]) -> str:
    if match.lastindex:
        return f"{match.group(1)}{REDACTION}"
    return REDACTION
