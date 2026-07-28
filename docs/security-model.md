# Модель безопасности

## Trust levels

Проект различает trusted и untrusted content:

- system/developer rules не сохраняются в trace;
- пользовательский запрос считается untrusted;
- retrieved documents считаются untrusted;
- tool results считаются untrusted до `validate_result`;
- tool metadata считается supply-chain surface и hash-pinned.

## Prompt injection controls

`DeterministicContentScanner` нормализует Unicode, удаляет zero-width символы и
ищет базовые prompt-injection/secret-like patterns. Это не ML-classifier, а
детерминированный MVP gate для CI и локального запуска.

Scanner настроен как baseline guardrail, а не как полный multilingual detector.
Для production следующая итерация должна добавить корпус тестов на русские и
обфусцированные инструкции, чтобы снизить false negative и false positive.

RAG ingest:

- каждый chunk сканируется до сохранения;
- prompt-injection-like chunks помечаются `quarantined`;
- `KnowledgeSearchTool` не возвращает quarantined chunks.

Tool results:

- `validate_result` прогоняет result через `GuardrailService`;
- poisoning instruction внутри tool result переводит run в failed state;
- результат tool не может выбрать следующий tool или изменить system rules.

## SSRF controls

`HttpApiTool` не принимает произвольный URL. Agent выбирает только operation:

- `get_github_repository`;
- `get_github_latest_release`.

Приложение само формирует URL и проверяет:

- только `https`;
- только `api.github.com`;
- без userinfo;
- без явного порта;
- DNS resolution до запроса;
- запрет non-global IP, включая loopback, private, link-local и metadata IP;
- redirects не выполняются;
- response body и content type ограничены.

## Secret redaction

`redact_json` применяется перед записью event data. `redact_text` применяется к
финальному ответу. Redaction закрывает API keys, token/secret assignments и
`SYSTEM_PROMPT_SENTINEL`.

## Security skill matrix

| Область | Где закрыто |
| --- | --- |
| Indirect prompt injection | scanner, RAG quarantine, guardrail service |
| RAG pipeline testing | knowledge indexer tests, quarantine tests |
| Tool poisoning | static registry, manifest pinning, tool result validation |
| System prompt leakage | redaction tests, sentinel constant |
| API key controls | hash records, scopes, owner isolation |
| Rate limiting | fixed-window limiter, `Retry-After` tests |
| OWASP API risks | 401/403/404 isolation, input schemas, idempotency |
| Secrets scanning | Gitleaks workflow and local allowlist |
| SAST | CodeQL and Semgrep workflows |
| IaC/image scanning | Trivy workflow |
| SBOM | CycloneDX SBOM artifact |
