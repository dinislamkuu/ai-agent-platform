# Архитектура

## Основная идея

Technical Research Agent построен как backend-сервис с явной state machine. Каждый
agent run хранит:

- текущий статус и счётчики в `agent_runs`;
- append-only события в `agent_events`;
- восстановимые snapshots в `agent_checkpoints`;
- вызовы инструментов в `agent_tool_calls`;
- локальную retrieval базу в `knowledge_documents` и `knowledge_chunks`.

Такой дизайн отделяет публичный trace от внутренних решений модели. В БД не
сохраняются скрытые reasoning chain или system prompt.

## Runtime flow

```text
START
  -> classify_request
  -> create_plan
  -> choose_tool
  -> execute_tool
  -> validate_result
  -> generate_answer
  -> END
```

`AgentGraphRunner` проверяет stopping rules перед каждым node: cancellation и
budget limit. Resume работает через `current_step`: worker может загрузить
последний checkpoint и продолжить с нужного node.

В текущем MVP узлы `classify_request`, `create_plan`, `choose_tool` и
`generate_answer` детерминированы. OpenAI-compatible client уже есть в
`app/integrations/llm`, но он ещё не подключён к default graph. Это осознанный
промежуточный слой: сначала фиксируется безопасный workflow, затем LLM получает
строго типизированные места входа.

## Tool boundary

Все tools регистрируются статически в `ToolRegistry`. Dynamic imports по имени от
модели запрещены. Manifest pinning фиксирует описание и JSON schemas каждого tool;
изменение surface требует обновления `app/tools/manifest.json`.

## Worker boundary

Worker получает jobs через Redis Streams, берёт per-run lock и вызывает
`AgentRunExecutor`. Повторная доставка message безопасна: terminal run не
исполняется повторно. Recovery requeues `queued`, `running` и `cancel_requested`
runs после рестарта.

Checkpoint сейчас пишется на границе executor после завершения graph. Для
production-grade recovery следующий слой должен сохранять checkpoint после
каждого node и идемпотентно записывать `agent_tool_calls` перед внешним вызовом.

## API boundary

HTTP API использует API keys с SHA-256 records, scopes и owner isolation. Клиент
видит `404` для чужого run, чтобы не раскрывать существование чужих объектов.
Rate limit возвращает `429` и `Retry-After`.
