"""Placeholder planning node.

План намеренно короткий и детерминированный. Свободный текст модели не управляет
orchestration на этом этапе.
"""

from app.agent.state import AgentState
from app.agent.transitions import complete_node_step


async def create_plan(state: AgentState) -> AgentState:
    if state.plan:
        return complete_node_step(state)
    return complete_node_step(state.model_copy(update={"plan": ["подготовить прямой ответ"]}))
