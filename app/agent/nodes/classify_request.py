"""Placeholder classification node.

На этапе skeleton узел не вызывает LLM. Он добавляет безопасное сообщение с
короткой технической классификацией, чтобы graph runner уже имел форму будущего
structured-output workflow.
"""

from app.agent.enums import AgentMessageRole, ContentTrustLevel
from app.agent.state import AgentMessage, AgentState
from app.agent.transitions import complete_node_step


async def classify_request(state: AgentState) -> AgentState:
    message = AgentMessage(
        role=AgentMessageRole.ASSISTANT,
        trust_level=ContentTrustLevel.DEVELOPER,
        content={"category": "direct_answer", "needs_tools": False},
    )
    return complete_node_step(state.model_copy(update={"messages": [*state.messages, message]}))
