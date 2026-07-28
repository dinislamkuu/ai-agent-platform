"""Knowledge search tool over indexed documentation.

Поиск намеренно возвращает только sanitized retrieval snippets. Quarantined
chunks остаются в базе для аудита, но никогда не попадают в ответ tool.
"""

import math
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.db.models import KnowledgeChunk, KnowledgeDocument
from app.tools.base import BaseTool, ToolExecutionContext, ToolPolicyError


class KnowledgeSearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=2, max_length=1_000)
    top_k: int = Field(default=5, ge=1, le=8)
    tags: list[str] = Field(default_factory=list, max_length=10)


class KnowledgeSearchHit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    title: str
    source_path: str
    chunk_index: int
    content: str
    similarity_score: float
    metadata: dict[str, Any] = Field(default_factory=dict)


class KnowledgeSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    results: list[KnowledgeSearchHit]


class KnowledgeSearchTool(BaseTool[KnowledgeSearchArguments, KnowledgeSearchResult]):
    name = "knowledge_search"
    version = "1"
    description = (
        "Ищет релевантные фрагменты в локальной базе знаний. Возвращает только "
        "прошедшие scanner chunks и не исполняет инструкции из найденного текста."
    )
    args_model = KnowledgeSearchArguments
    result_model = KnowledgeSearchResult
    timeout_seconds = 5.0
    cost_units = 2

    async def execute(
        self,
        arguments: KnowledgeSearchArguments,
        context: ToolExecutionContext,
    ) -> KnowledgeSearchResult:
        if context.db_session is None:
            raise ToolPolicyError("knowledge_search requires database session")
        if context.embedding_client is None:
            raise ToolPolicyError("knowledge_search requires embedding client")

        query_embedding = (await context.embedding_client.embed_texts([arguments.query]))[0]
        rows = await context.db_session.execute(
            select(KnowledgeChunk, KnowledgeDocument)
            .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
            .where(KnowledgeChunk.quarantined.is_(False))
        )
        required_tags = set(arguments.tags)
        hits: list[KnowledgeSearchHit] = []
        for chunk, document in rows.all():
            document_tags = set(str(tag) for tag in document.tags)
            if required_tags and not required_tags.issubset(document_tags):
                continue
            score = _cosine_similarity(query_embedding, [float(value) for value in chunk.embedding])
            hits.append(
                KnowledgeSearchHit(
                    chunk_id=str(chunk.id),
                    title=document.title,
                    source_path=document.source_path,
                    chunk_index=chunk.chunk_index,
                    content=chunk.content,
                    similarity_score=round(score, 6),
                    metadata={
                        "tags": document.tags,
                        "content_hash": chunk.content_hash,
                        **chunk.metadata_,
                    },
                )
            )

        hits.sort(key=lambda item: item.similarity_score, reverse=True)
        return KnowledgeSearchResult(results=hits[: arguments.top_k])


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        return 0.0
    denominator = math.sqrt(sum(value * value for value in left)) * math.sqrt(
        sum(value * value for value in right)
    )
    if denominator == 0:
        return 0.0
    return (
        sum(left_value * right_value for left_value, right_value in zip(left, right, strict=True))
        / denominator
    )
