"""CLI для переиндексации локальной базы знаний."""

import argparse
import asyncio
from pathlib import Path

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.integrations.embeddings import FakeEmbeddingClient, OpenAICompatibleEmbeddingClient
from app.services.knowledge_indexer import KnowledgeIndexer


def main() -> None:
    asyncio.run(_main())


async def _main() -> None:
    parser = argparse.ArgumentParser(description="Переиндексировать Markdown knowledge base.")
    parser.add_argument("--knowledge-dir", default=None)
    parser.add_argument("--fake-embeddings", action="store_true")
    args = parser.parse_args()

    settings = Settings()
    knowledge_dir = Path(args.knowledge_dir or settings.knowledge_dir)
    embedding_client = _build_embedding_client(settings, force_fake=args.fake_embeddings)
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        results = await KnowledgeIndexer(
            session=session,
            embedding_client=embedding_client,
        ).index_directory(knowledge_dir)
    await engine.dispose()
    for result in results:
        status = "indexed" if result.indexed else "unchanged"
        print(
            f"{result.source_path}: {status}, chunks={result.chunks_created}, "
            f"quarantined={result.quarantined_chunks}"
        )


def _build_embedding_client(
    settings: Settings, *, force_fake: bool
) -> FakeEmbeddingClient | OpenAICompatibleEmbeddingClient:
    if force_fake or settings.llm_api_key is None:
        return FakeEmbeddingClient(dimensions=settings.embedding_dimensions)
    return OpenAICompatibleEmbeddingClient(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        model=settings.embedding_model,
        timeout_seconds=settings.llm_read_timeout_seconds,
    )


if __name__ == "__main__":
    main()
