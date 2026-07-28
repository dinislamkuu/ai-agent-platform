# Technical Research Agent

`tool-using-ai-agent` — портфолио-проект backend платформы для технического AI-агента.
Агент принимает запрос, ведёт typed state machine, выбирает только allowlisted tools,
сохраняет checkpoint/state/event trace и возвращает структурированный технический результат.

Проект намеренно не использует CrewAI/LangGraph в production path. Главная цель MVP —
показать контроль над orchestration, tool security, recovery и API boundaries без скрытой
магии фреймворка.

## Что уже реализовано

- FastAPI приложение с health/readiness/metrics.
- Async SQLAlchemy модели для runs, events, checkpoints, tool calls и knowledge base.
- Alembic migrations для PostgreSQL и pgvector.
- Typed agent state machine с явными terminal statuses.
- OpenAI-compatible chat client и embeddings client.
- Allowlisted tools: `calculator`, `usage_statistics`, `knowledge_search`, `http_api`.
- Redis Streams worker adapter, lock service и checkpoint recovery.
- API key auth, scopes, owner isolation, fixed-window rate limiting и idempotency key.
- Guardrails: content scanner, RAG quarantine, tool result validation, redaction.
- CI/security gates: ruff, mypy, pytest, Alembic SQL, CodeQL, Semgrep, Gitleaks, Trivy, SBOM.

## Текущие ограничения MVP

- LLM client реализован и покрыт тестами, но default graph пока использует
  детерминированные узлы выбора инструмента и генерации ответа.
- Схема knowledge base создаёт pgvector column и HNSW index, но текущий
  `KnowledgeSearchTool` выполняет cosine ranking в Python, чтобы unit tests
  оставались SQLite-friendly.
- Worker читает Redis Stream и запускается отдельным процессом, но checkpoint
  сейчас сохраняется после выполнения graph целиком, а не после каждого node.
- `max_steps` не считается количеством внутренних nodes; в текущем MVP это
  публичный лимит будущих tool-итераций, а не resume index graph.

## Локальный запуск

```bash
docker compose up -d postgres redis
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload
```

Health endpoints:

```bash
curl http://127.0.0.1:8000/health/live
curl http://127.0.0.1:8000/health/ready
curl http://127.0.0.1:8000/metrics/
```

## API key record

```bash
agent-create-api-key \
  --key-id demo \
  --owner-id 00000000-0000-0000-0000-000000000001 \
  --api-key local-demo-key \
  --scopes runs:create,runs:read
```

Полученный record положить в `API_KEY_RECORDS`.

## Индексация базы знаний

```bash
agent-index-knowledge --knowledge-dir data/knowledge --fake-embeddings
```

Для production-like embeddings укажи `LLM_API_KEY`, `LLM_BASE_URL` и `EMBEDDING_MODEL`.

## Проверки

```bash
ruff format --check .
ruff check .
mypy app tests
pytest
alembic upgrade head --sql >/tmp/alembic.sql
```

## Документация

- [Архитектура](docs/architecture.md)
- [Модель безопасности](docs/security-model.md)
- [ADR-0001: собственная state machine](docs/adr/0001-state-machine.md)
- [Demo сценарии](docs/demo.md)
