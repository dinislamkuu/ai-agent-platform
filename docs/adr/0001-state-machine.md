# ADR-0001: собственная state machine вместо LangGraph в MVP

## Статус

Принято.

## Контекст

Проект нужен как портфолио backend/AI platform/security work. Для интервью важно
показать, где именно реализованы transitions, checkpointing, cancellation,
retries и tool boundaries.

## Решение

MVP использует собственный `AgentGraphRunner` и typed `AgentState`.

LangGraph не используется в production path первой версии. Его можно сравнить
позже отдельной ADR или экспериментальной веткой.

## Последствия

Плюсы:

- transitions видны в коде и покрыты тестами;
- легче объяснить recovery и terminal statuses;
- security checks не спрятаны внутри framework hooks.

Минусы:

- нужно самостоятельно поддерживать graph execution semantics;
- advanced routing и parallel branches придётся проектировать отдельно.

Для текущего scope tradeoff оправдан: проект показывает инженерный контроль над
agent runtime, а не умение подключить orchestration framework.
