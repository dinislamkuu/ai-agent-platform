"""Deterministic tool decision node для MVP orchestration.

Позже этот выбор сможет прийти из structured LLM output. Сейчас правила явные:
они не доверяют свободному тексту модели и выбирают только allowlisted tools.
"""

from app.agent.state import AgentState, ToolCall
from app.agent.transitions import complete_node_step


async def choose_tool(state: AgentState) -> AgentState:
    if state.tool_calls:
        return complete_node_step(state)

    query = state.user_query.lower()
    tool_call = _tool_call_for_query(query)
    if tool_call is None:
        return complete_node_step(state)
    return complete_node_step(
        state.model_copy(update={"tool_calls": [*state.tool_calls, tool_call]})
    )


def _tool_call_for_query(query: str) -> ToolCall | None:
    if any(marker in query for marker in ["calculate", "посчитай", "вычисли", "2 +", "2+"]):
        return ToolCall(
            tool_name="calculator", arguments={"expression": _extract_expression(query)}
        )
    if any(marker in query for marker in ["базе знаний", "knowledge", "rate limiting", "rag"]):
        return ToolCall(
            tool_name="knowledge_search",
            arguments={"query": query, "top_k": 3},
        )
    if "github" in query and any(marker in query for marker in ["release", "релиз"]):
        return ToolCall(
            tool_name="http_api",
            arguments={
                "operation": "get_github_latest_release",
                "owner": "openai",
                "repository": "openai-python",
            },
        )
    if "github" in query:
        return ToolCall(
            tool_name="http_api",
            arguments={
                "operation": "get_github_repository",
                "owner": "openai",
                "repository": "openai-python",
            },
        )
    return None


def _extract_expression(query: str) -> str:
    for marker in ["посчитай", "вычисли", "calculate"]:
        if marker in query:
            return query.split(marker, 1)[1].strip(" :.")
    return query.strip()
