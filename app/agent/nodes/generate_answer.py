"""Placeholder final answer node."""

from app.agent.state import AgentState
from app.agent.transitions import complete_node_step, complete_run


async def generate_answer(state: AgentState) -> AgentState:
    progressed = complete_node_step(state)
    if progressed.is_terminal:
        return progressed
    return complete_run(progressed, "Минимальный ответ будет заменён LLM-слоем на следующем этапе.")
