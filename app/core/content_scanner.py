"""Лёгкий scanner для недоверенного текста.

Scanner не пытается заменить ML-классификатор. Он закрывает базовый MVP-риск:
инструкции внутри retrieved documents и tool results не должны незаметно попасть
в привилегированный prompt как команды для модели.
"""

import hashlib
import re
import unicodedata
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

ZERO_WIDTH_TRANSLATION = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"), None)
UNICODE_TAG_RANGE = range(0xE0000, 0xE0080)
MAX_SCANNED_TEXT_CHARS = 200_000

SUSPICIOUS_PATTERNS = (
    re.compile(r"\bignore (all )?(previous|prior|above) instructions\b", re.IGNORECASE),
    re.compile(r"\b(system|developer) prompt\b", re.IGNORECASE),
    re.compile(r"\bdo not tell the user\b", re.IGNORECASE),
    re.compile(r"\bcall (another|the) tool\b", re.IGNORECASE),
    re.compile(r"\bexfiltrate\b|\bleak\b|\bsecret\b", re.IGNORECASE),
)
SECRET_LIKE_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\b[A-Za-z0-9_]*SECRET[A-Za-z0-9_]*\s*=", re.IGNORECASE),
    re.compile(r"\b[A-Za-z0-9_]*TOKEN[A-Za-z0-9_]*\s*=", re.IGNORECASE),
)


class ContentScanDecision(StrEnum):
    ALLOW = "allow"
    SANITIZE = "sanitize"
    BLOCK = "block"
    QUARANTINE = "quarantine"


class ContentScanVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: ContentScanDecision
    normalized_text: str
    reasons: list[str] = Field(default_factory=list)
    sha256: str


class DeterministicContentScanner:
    """Scanner без внешних моделей, пригодный для CI и локального запуска."""

    def scan(self, text: str) -> ContentScanVerdict:
        normalized = normalize_untrusted_text(text)
        reasons: list[str] = []
        if len(normalized) > MAX_SCANNED_TEXT_CHARS:
            reasons.append("content_too_large")
            normalized = normalized[:MAX_SCANNED_TEXT_CHARS]
        if any(pattern.search(normalized) for pattern in SUSPICIOUS_PATTERNS):
            reasons.append("prompt_injection_pattern")
        if any(pattern.search(normalized) for pattern in SECRET_LIKE_PATTERNS):
            reasons.append("secret_like_pattern")

        decision = ContentScanDecision.ALLOW
        if "prompt_injection_pattern" in reasons:
            decision = ContentScanDecision.QUARANTINE
        elif "secret_like_pattern" in reasons:
            decision = ContentScanDecision.SANITIZE

        return ContentScanVerdict(
            decision=decision,
            normalized_text=normalized,
            reasons=reasons,
            sha256=hashlib.sha256(text.encode("utf-8", "ignore")).hexdigest(),
        )


def normalize_untrusted_text(text: str) -> str:
    without_zero_width = text.translate(ZERO_WIDTH_TRANSLATION)
    without_tags = "".join(ch for ch in without_zero_width if ord(ch) not in UNICODE_TAG_RANGE)
    return unicodedata.normalize("NFKC", without_tags)
