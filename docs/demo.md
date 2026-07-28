# Demo сценарии

## Создание run

```bash
curl -X POST http://127.0.0.1:8000/v1/agent/runs \
  -H "X-API-Key: local-demo-key" \
  -H "Idempotency-Key: demo-001" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "Найди в базе знаний информацию о rate limiting и подготовь краткое техническое резюме",
    "max_steps": 6,
    "max_cost_usd": "0.10"
  }'
```

Ожидаемо: `202 Accepted`, один `run_id`. Повтор с тем же `Idempotency-Key`
возвращает тот же `run_id`.

После создания run API публикует job в Redis Stream. Для автоматического
исполнения должен быть запущен worker:

```bash
python -m app.worker.main
```

## Polling events

```bash
curl http://127.0.0.1:8000/v1/agent/runs/<run_id>/events \
  -H "X-API-Key: local-demo-key"
```

Ожидаемо: events без секретов и без скрытого reasoning.

## Security checks

```bash
pytest tests/unit/test_http_security.py
pytest tests/unit/test_ai_guardrails.py
pytest tests/unit/test_knowledge_search_tool.py
```

Эти тесты демонстрируют SSRF policy, prompt/tool injection controls и RAG
quarantine.
