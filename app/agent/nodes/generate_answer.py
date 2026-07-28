"""Final answer node for deterministic MVP reports."""

from app.agent.enums import ToolCallStatus
from app.agent.state import AgentState
from app.agent.transitions import complete_node_step, complete_run
from app.core.redaction import redact_text


async def generate_answer(state: AgentState) -> AgentState:
    progressed = complete_node_step(state)
    if progressed.is_terminal:
        return progressed
    return complete_run(progressed, redact_text(_build_final_answer(progressed)))


def _build_final_answer(state: AgentState) -> str:
    succeeded_calls = [
        tool_call for tool_call in state.tool_calls if tool_call.status == ToolCallStatus.SUCCEEDED
    ]
    if not succeeded_calls:
        return "Прямой ответ: запрос не требует инструментов в текущем MVP."

    latest = succeeded_calls[-1]
    payload = latest.result or {}
    data = payload.get("data") if isinstance(payload, dict) else None
    if latest.tool_name == "calculator" and isinstance(data, dict):
        return f"Результат вычисления: {data.get('result')}."
    if latest.tool_name == "knowledge_search" and isinstance(data, dict):
        sources = [item.get("source_path") for item in data.get("results", [])]
        return "Найден контекст в базе знаний. Источники: " + ", ".join(
            str(item) for item in sources
        )
    if latest.tool_name == "http_api" and isinstance(data, dict):
        return f"GitHub API вернул статус {data.get('status_code')} для {data.get('url')}."
    return "Инструмент выполнен, результат сохранён в trace."
