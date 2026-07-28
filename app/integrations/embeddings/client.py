"""Embedding client interfaces.

Fake provider нужен для deterministic tests и локального demo без сетевых
вызовов. OpenAI-compatible provider использует тот же protocol, чтобы
KnowledgeSearchTool не зависел от конкретного vendor SDK.
"""

import hashlib
import math
from typing import Any, Protocol, runtime_checkable

import httpx


@runtime_checkable
class EmbeddingClient(Protocol):
    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Возвращает embedding для каждого входного текста в том же порядке."""


class FakeEmbeddingClient:
    def __init__(self, dimensions: int = 8) -> None:
        self._dimensions = dimensions

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def _embed(self, text: str) -> list[float]:
        buckets = [0.0] * self._dimensions
        for token in text.lower().split():
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            buckets[digest[0] % self._dimensions] += 1.0
        norm = math.sqrt(sum(value * value for value in buckets)) or 1.0
        return [value / norm for value in buckets]


class OpenAICompatibleEmbeddingClient:
    """Минимальный client для `/v1/embeddings` без привязки к OpenAI SDK."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 30.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
            response = await client.post(
                f"{self._base_url}/v1/embeddings",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={"model": self._model, "input": texts},
            )
            response.raise_for_status()
        payload: dict[str, Any] = response.json()
        items = sorted(payload.get("data", []), key=lambda item: item.get("index", 0))
        embeddings = [item["embedding"] for item in items]
        if len(embeddings) != len(texts):
            raise ValueError("embedding provider returned unexpected item count")
        return embeddings
