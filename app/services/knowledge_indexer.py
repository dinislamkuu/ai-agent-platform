"""Индексирует локальные Markdown-документы в knowledge base.

Сервис отвечает за ingest boundary: текст из файлов считается недоверенным,
нормализуется scanner'ом и может быть помещён в quarantine до того, как agent
получит шанс использовать его как retrieval context.
"""

import asyncio
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.content_scanner import ContentScanDecision, DeterministicContentScanner
from app.db.models import KnowledgeChunk, KnowledgeDocument
from app.integrations.embeddings import EmbeddingClient

MAX_CHUNK_CHARS = 1_200


@dataclass(frozen=True)
class KnowledgeIndexResult:
    source_path: str
    indexed: bool
    chunks_created: int
    quarantined_chunks: int
    checksum: str


class KnowledgeIndexer:
    def __init__(
        self,
        *,
        session: AsyncSession,
        embedding_client: EmbeddingClient,
        scanner: DeterministicContentScanner | None = None,
    ) -> None:
        self._session = session
        self._embedding_client = embedding_client
        self._scanner = scanner or DeterministicContentScanner()

    async def index_directory(self, knowledge_dir: Path) -> list[KnowledgeIndexResult]:
        markdown_files = await asyncio.to_thread(_list_markdown_files, knowledge_dir)
        results: list[KnowledgeIndexResult] = []
        for path in markdown_files:
            results.append(await self.index_file(path, root_dir=knowledge_dir))
        return results

    async def index_file(self, path: Path, *, root_dir: Path | None = None) -> KnowledgeIndexResult:
        raw_text = await asyncio.to_thread(path.read_text, encoding="utf-8")
        checksum = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
        source_path = _source_path(path, root_dir)
        existing = await self._find_document(source_path)
        if existing is not None and existing.checksum == checksum:
            return KnowledgeIndexResult(source_path, False, 0, 0, checksum)

        title, tags, body = _parse_markdown_metadata(raw_text, fallback_title=path.stem)
        chunks = _chunk_markdown(body)
        embeddings = await self._embedding_client.embed_texts(chunks)

        if existing is None:
            document = KnowledgeDocument(
                source_path=source_path,
                title=title,
                tags=tags,
                checksum=checksum,
            )
            self._session.add(document)
            await self._session.flush()
        else:
            document = existing
            document.title = title
            document.tags = tags
            document.checksum = checksum
            await self._session.execute(
                delete(KnowledgeChunk).where(KnowledgeChunk.document_id == document.id)
            )

        quarantined = 0
        for index, (chunk, embedding) in enumerate(zip(chunks, embeddings, strict=True)):
            verdict = self._scanner.scan(chunk)
            is_quarantined = verdict.decision in {
                ContentScanDecision.BLOCK,
                ContentScanDecision.QUARANTINE,
            }
            if is_quarantined:
                quarantined += 1
            self._session.add(
                KnowledgeChunk(
                    document_id=document.id,
                    chunk_index=index,
                    content=verdict.normalized_text,
                    content_hash=verdict.sha256,
                    embedding=embedding,
                    metadata_={
                        "scan_decision": verdict.decision.value,
                        "scan_reasons": verdict.reasons,
                    },
                    quarantined=is_quarantined,
                )
            )

        await self._session.commit()
        return KnowledgeIndexResult(source_path, True, len(chunks), quarantined, checksum)

    async def _find_document(self, source_path: str) -> KnowledgeDocument | None:
        result = await self._session.execute(
            select(KnowledgeDocument).where(KnowledgeDocument.source_path == source_path)
        )
        return result.scalar_one_or_none()


def _source_path(path: Path, root_dir: Path | None) -> str:
    if root_dir is None:
        return path.as_posix()
    return path.relative_to(root_dir).as_posix()


def _list_markdown_files(knowledge_dir: Path) -> list[Path]:
    return sorted(path for path in knowledge_dir.rglob("*.md") if path.is_file())


def _parse_markdown_metadata(text: str, *, fallback_title: str) -> tuple[str, list[str], str]:
    tags: list[str] = []
    body = text
    title = fallback_title.replace("-", " ").strip().title()
    if text.startswith("---\n"):
        _, frontmatter, rest = text.split("---", 2)
        body = rest.lstrip()
        for line in frontmatter.splitlines():
            key, _, value = line.partition(":")
            if key.strip().lower() == "tags":
                tags = [item.strip() for item in value.split(",") if item.strip()]
    for line in body.splitlines():
        if line.startswith("# "):
            title = line.removeprefix("# ").strip()
            break
    return title, tags, body


def _chunk_markdown(text: str) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        next_chunk = f"{current}\n\n{paragraph}".strip() if current else paragraph
        if len(next_chunk) <= MAX_CHUNK_CHARS:
            current = next_chunk
            continue
        if current:
            chunks.append(current)
        current = paragraph
    if current:
        chunks.append(current)
    return chunks or [text.strip()]
