"""Workflow test: the full supervisor graph with scripted LLM and fake agents.

Replays a recorded-style LLM script (intent -> plan -> judge) deterministically
so the graph's routing, Send fan-out, reducers and replanning are exercised
without network or database.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from backend.orchestration.state import (
    AgentInput,
    AgentName,
    AgentOutput,
    Finding,
    SellerOSState,
    new_state,
)
from backend.orchestration.supervisor import GraphRuntime, build_supervisor_graph
from backend.services.model_router.providers.base import ChatResult, Message, Usage
from backend.services.model_router.router import ModelRouter
from backend.tools.gateway import ToolGateway
from backend.tools.registry import ToolRegistry

PLAN = {
    "reasoning": "need shop metrics and product ranking",
    "tasks": [
        {
            "task_key": "shop_metrics",
            "agent": "analytics",
            "description": "GMV trend",
            "dependencies": [],
        },
        {
            "task_key": "product_rank",
            "agent": "product",
            "description": "Top products",
            "dependencies": [],
        },
        {
            "task_key": "summary_task",
            "agent": "analytics",
            "description": "Combine",
            "dependencies": ["shop_metrics", "product_rank"],
        },
    ],
}

INTENT = {
    "task_type": "sales_analysis",
    "entities": {},
    "time_range": {"start": None, "end": None},
    "confidence": 0.9,
}
JUDGE = {"business_logic_valid": True, "should_replan": False, "feedback": "good"}


class ScriptedRouter(ModelRouter):
    """ModelRouter that replays a list of JSON replies in order."""

    def __init__(self, replies: list[dict[str, Any]]) -> None:
        self._replies = list(replies)
        self.calls: list[list[Message]] = []

    async def chat(self, alias: str, messages: list[Message], **_kwargs: Any) -> ChatResult:  # type: ignore[override]
        self.calls.append(messages)
        reply = self._replies.pop(0) if self._replies else {"summary": "done"}
        return ChatResult(
            content=json.dumps(reply),
            usage=Usage(prompt_tokens=1, completion_tokens=1, total_tokens=2),
            provider="fake",
            model="fake",
        )

    async def aclose(self) -> None:  # pragma: no cover
        return None


def _runner_factory(fail_keys: set[str] | None = None):
    fail_keys = fail_keys or set()

    class FakeRunner:
        def __init__(self, agent: AgentName) -> None:
            self._agent = agent

        async def run(self, task: AgentInput) -> AgentOutput:
            if task.task_key in fail_keys:
                raise RuntimeError("boom")
            return AgentOutput(
                task_key=task.task_key,
                agent=self._agent,
                status="completed",
                summary=f"{task.task_key} ok",
                findings=[
                    Finding(claim="gmv up", evidence_refs=["metric:gmv"], source_type="metric")
                ],
                metrics={"gmv": 100},
                confidence="high",
            )

    return lambda agent, _ctx: FakeRunner(agent)


async def _run_graph(
    *, replies: list[dict[str, Any]], fail_keys: set[str] | None = None, judge: bool = False
) -> SellerOSState:
    runtime = GraphRuntime(
        router=ScriptedRouter(replies),
        gateway=ToolGateway(ToolRegistry()),
        session=Any,  # type: ignore[arg-type]
        runner_factory=_runner_factory(fail_keys),
        judge_enabled=judge,
    )
    graph = build_supervisor_graph(runtime).compile()
    initial = new_state(
        workflow_id="wf_test", tenant_id=1, shop_id=2, user_query="how are sales?", currency="THB"
    )
    final: SellerOSState = dict(initial)  # type: ignore[assignment]
    async for update in graph.astream(initial, stream_mode="updates"):
        for branch in update.values():
            if isinstance(branch, dict):
                for key, value in branch.items():
                    if key in {"agent_results"}:
                        final[key] = {**final.get(key, {}), **value}  # type: ignore[literal-required]
                    elif key in {"completed_tasks", "failed_tasks", "errors", "evaluation_results"}:
                        final[key] = [*final.get(key, []), *value]  # type: ignore[literal-required]
                    else:
                        final[key] = value  # type: ignore[literal-required]
    return final


@pytest.mark.asyncio
async def test_full_workflow_completes_all_tasks() -> None:
    final = await _run_graph(replies=[INTENT, PLAN])
    assert set(final["completed_tasks"]) == {"shop_metrics", "product_rank", "summary_task"}
    assert final["final_report"]["status"] == "completed"
    assert {s["task_key"] for s in final["final_report"]["sections"]} == {
        "shop_metrics",
        "product_rank",
        "summary_task",
    }


@pytest.mark.asyncio
async def test_failed_task_produces_partial_report_with_errors() -> None:
    final = await _run_graph(replies=[INTENT, PLAN], fail_keys={"product_rank"})
    assert "product_rank" in final["failed_tasks"]
    report = final["final_report"]
    assert report["status"] == "partial"
    assert report["failed_tasks"] == ["product_rank"]
    assert any(e.get("task") == "product_rank" for e in report["errors"])


@pytest.mark.asyncio
async def test_judge_replan_is_bounded_and_reuses_completed_tasks() -> None:
    judge_replan = {
        "business_logic_valid": False,
        "should_replan": True,
        "feedback": "missing data",
    }
    # Replies: intent, plan, judge(replan) -> plan again, judge(replan) -> plan again, judge(stop)
    replies = [INTENT, PLAN, judge_replan, PLAN, judge_replan, PLAN, judge_replan]
    final = await _run_graph(replies=replies, judge=True)
    # Replans are capped at 2; completed tasks are kept, not re-run.
    assert final["replan_count"] == 2
    assert set(final["completed_tasks"]) == {"shop_metrics", "product_rank", "summary_task"}


@pytest.mark.asyncio
async def test_invalid_plan_falls_back_to_heuristic() -> None:
    bad_plan = {"tasks": [{"task_key": "x", "agent": "not_an_agent", "description": "d"}]}
    final = await _run_graph(replies=[INTENT, bad_plan])
    # parse_plan rejects the unknown agent -> heuristic plan runs instead.
    assert final["final_report"]["status"] == "completed"
    assert final["completed_tasks"]
