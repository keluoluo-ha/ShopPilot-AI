"""Tool registry: declarative specs, risk levels and per-agent permissions.

Every tool is defined here once:

    spec   - name, description, JSON schema (what the LLM sees)
    risk   - L0 read-only by default; anything else needs explicit approval
    agents - which agents may call it (the gateway enforces this, not the prompt)

Handlers live in `backend/tools/handlers.py` and receive a `ToolContext`.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from backend.orchestration.state import AgentName, RiskLevel
from backend.services.model_router.router import ModelRouter

Handler = Callable[["ToolContext", dict[str, Any]], Awaitable[dict[str, Any]]]


class ToolPermissionError(Exception):
    """The calling agent is not allowed to use this tool."""


class ToolRiskError(Exception):
    """The tool has a risk level that requires human approval."""


class ToolSpec(BaseModel):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    description: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    risk: RiskLevel = RiskLevel.L0
    agents: set[AgentName] = Field(default_factory=set)
    timeout_seconds: float = 30.0


@dataclass
class ToolContext:
    """Everything a tool handler may use. Tenant scope is fixed here."""

    session: AsyncSession
    tenant_id: int
    shop_id: int
    workflow_id: str
    task_key: str
    agent: AgentName
    router: ModelRouter | None = None
    market: str = ""
    currency: str = ""
    extras: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RegisteredTool:
    spec: ToolSpec
    handler: Handler


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}

    def register(self, spec: ToolSpec, handler: Handler) -> None:
        if spec.name in self._tools:
            raise ValueError(f"Tool already registered: {spec.name}")
        self._tools[spec.name] = RegisteredTool(spec=spec, handler=handler)

    def get(self, name: str) -> RegisteredTool:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise KeyError(f"Unknown tool: {name}") from exc

    def all(self) -> list[RegisteredTool]:
        return list(self._tools.values())

    def names(self) -> set[str]:
        return set(self._tools)

    def for_agent(self, agent: AgentName) -> list[RegisteredTool]:
        return [tool for tool in self._tools.values() if agent in tool.spec.agents]

    def specs_for_agent(self, agent: AgentName) -> list[ToolSpec]:
        return [tool.spec for tool in self.for_agent(agent)]
