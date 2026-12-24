"""Agent registry: names, model aliases and runner construction."""

from __future__ import annotations

from backend.agents.runtime import AgentRunner
from backend.orchestration.state import AgentName
from backend.services.model_router.router import ModelRouter
from backend.tools.gateway import ToolGateway
from backend.tools.registry import ToolContext

# Model aliases per agent (resolve through config/models.yaml).
AGENT_MODEL_ALIASES: dict[AgentName, str] = {
    AgentName.SUPERVISOR: "supervisor",
    AgentName.ANALYTICS: "reasoning",
    AgentName.PRODUCT: "fast",
    AgentName.RESEARCH: "fast",
    AgentName.OPERATIONS: "fast",
    AgentName.CONTENT: "fast",
    AgentName.INFLUENCER: "fast",
    AgentName.ADS: "fast",
    AgentName.FINANCE: "reasoning",
}


def available_agents() -> set[AgentName]:
    return set(AGENT_MODEL_ALIASES)


def model_alias(agent: AgentName) -> str:
    return AGENT_MODEL_ALIASES[agent]


def build_agent_runner(
    agent: AgentName,
    *,
    router: ModelRouter,
    gateway: ToolGateway,
    tool_context: ToolContext,
) -> AgentRunner:
    return AgentRunner(
        agent=agent,
        router=router,
        gateway=gateway,
        tool_context=tool_context,
        model_alias=model_alias(agent),
    )


__all__ = [
    "AGENT_MODEL_ALIASES",
    "AgentName",
    "AgentRunner",
    "available_agents",
    "build_agent_runner",
    "model_alias",
]
