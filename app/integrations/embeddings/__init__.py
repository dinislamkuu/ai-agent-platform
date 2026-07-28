"""Embedding providers."""

from app.integrations.embeddings.client import (
    EmbeddingClient,
    FakeEmbeddingClient,
    OpenAICompatibleEmbeddingClient,
)

__all__ = ["EmbeddingClient", "FakeEmbeddingClient", "OpenAICompatibleEmbeddingClient"]
