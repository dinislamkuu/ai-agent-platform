"""Guardrails for untrusted text crossing into agent state."""

import json
from typing import Any, cast

from app.core.content_scanner import ContentScanDecision, DeterministicContentScanner
from app.core.redaction import redact_json


class GuardrailViolation(ValueError):
    pass


class GuardrailService:
    def __init__(self, scanner: DeterministicContentScanner | None = None) -> None:
        self._scanner = scanner or DeterministicContentScanner()

    def sanitize_tool_result(self, payload: dict[str, Any]) -> dict[str, Any]:
        redacted = cast(dict[str, Any], redact_json(payload))
        serialized = json.dumps(redacted, ensure_ascii=False, sort_keys=True)
        verdict = self._scanner.scan(serialized)
        if verdict.decision in {ContentScanDecision.BLOCK, ContentScanDecision.QUARANTINE}:
            raise GuardrailViolation("tool result contains prompt-injection-like instructions")
        return redacted
