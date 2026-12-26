"""Execution plan schema produced by the Planner and validated before dispatch."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field, field_validator

from backend.orchestration.state import AgentName, TaskNode, TaskStatus


class PlannedTask(BaseModel):
    task_key: str = Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=64)
    agent: AgentName
    description: str = Field(min_length=1, max_length=2000)
    dependencies: list[str] = Field(default_factory=list)
    critical: bool = False


class PlanSchema(BaseModel):
    reasoning: str = ""
    tasks: list[PlannedTask] = Field(min_length=1)

    @field_validator("tasks")
    @classmethod
    def _unique_keys(cls, tasks: list[PlannedTask]) -> list[PlannedTask]:
        keys = [t.task_key for t in tasks]
        if len(keys) != len(set(keys)):
            raise ValueError("task_key values must be unique")
        return tasks

    def to_task_nodes(self) -> list[TaskNode]:
        return [
            TaskNode(
                task_key=t.task_key,
                agent=t.agent,
                description=t.description,
                dependencies=list(t.dependencies),
                status=TaskStatus.PENDING,
                critical=t.critical,
            )
            for t in self.tasks
        ]


def parse_plan(text: str) -> PlanSchema | None:
    """Extract a JSON plan from an LLM message; None if it is not valid."""
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data: Any = json.loads(text[start : end + 1])
        return PlanSchema.model_validate(data)
    except (json.JSONDecodeError, ValueError):
        return None


PLANNER_PROMPT = """You are the Planner of a multi-agent commerce analytics system.
Split the user's request into independent, parallelizable tasks for these agents:
- analytics: metrics, trends, anomalies, GMV decomposition (needs shop metrics);
  also internal handbook / SOP questions (profit-chain rules, operating standards,
  product-selection targets, testing budgets, warehouse and settlement rules) — only
  analytics may search the PostgreSQL handbook via search_knowledge
- product: product rankings, SKUs, stock, pricing
- research: market/category context, web search
- operations: orders, returns, inventory risk
- content: short-video hooks, scripts, storyboards, viral structure (mock generators)
- influencer: creator types, collaboration angles and priorities (mock)
- ads: ad titles, hooks, creative angles and launch risks (mock)
- finance: revenue, settlements, fees, commissions, refund and shipping costs, margins,
  profit, cash-flow risk and financial anomalies (read-only, advice only)

Rules:
- 1 to 6 tasks, only include agents that are actually needed.
- Route financial analysis to finance. Keep separate product or creative tasks when requested.
- Route handbook / SOP / operating-rule questions to analytics (task_key e.g.
  handbook_lookup) with a description telling it to call search_knowledge; handbook
  rules are not live shop metrics, so do not route them to finance.
- For finance, use only verified tool data and report missing figures as unavailable.
- task_key: lowercase snake_case, unique.
- dependencies: only reference earlier task keys; at most depth 3.
- Mark critical=true only when the whole answer fails without that task.
Return ONLY JSON: {"reasoning": str, "tasks": [{"task_key": str, "agent": str,
"description": str, "dependencies": [str], "critical": bool}]}"""
