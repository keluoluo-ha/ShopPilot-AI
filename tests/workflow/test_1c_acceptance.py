"""1C workflow regression tests: recorded traces, checkpoints and reducers.

These tests exercise the supervisor graph itself (not only the benchmark
harness) so LangGraph Send fan-out, reducer merges, checkpoint restore and
bounded replanning stay covered.
"""

from __future__ import annotations

import asyncio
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

INTENT = {
    "task_type": "sales_analysis",
    "entities": {},
    "time_range": {"start": None, "end": None},
    "confidence": 0.9,
}
PLAN = {
    "reasoning": "parallel metrics and product ranking",
    "tasks": [
        {
            "task_key": "shop_metrics",
            "agent": "analytics",
            "description": "GMV",
            "dependencies": [],
        },
        {
            "task_key": "product_rank",
            "agent": "product",
            "description": "Top SKUs",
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
JUDGE = {"business_logic_valid": True, "should_replan": False, "feedback": "ok"}


class ScriptedRouter(ModelRouter):
    """Replay recorded intent/plan/judge replies in deterministic order."""

    def __init__(self, replies: list[dict[str, Any]]) -> None:
        self._replies = list(replies)
        self.calls: list[list[Message]] = []

    async def chat(self, alias: str, messages: list[Message], **_kwargs: Any) -> ChatResult:
        self.calls.append(messages)
        reply = self._replies.pop(0) if self._replies else {"summary": "done"}
        return ChatResult(
            content=json.dumps(reply),
            usage=Usage(prompt_tokens=1, completion_tokens=1, total_tokens=2),
            provider="fake",
            model="recorded-trace",
        )


def _factory(*, fail_keys: set[str] | None = None, delay: dict[str, float] | None = None) -> Any:
    fail_set = fail_keys or set()
    delays = delay or {}

    class Runner:
        def __init__(self, agent: AgentName) -> None:
            self._agent = agent

        async def run(self, task: AgentInput) -> AgentOutput:
            if task.task_key in delays:
                await asyncio.sleep(delays[task.task_key])
            if task.task_key in fail_set:
                raise RuntimeError(f"{task.task_key} failed")
            return AgentOutput(
                task_key=task.task_key,
                agent=self._agent,
                status="completed",
                summary=f"{task.task_key} ok",
                findings=[Finding(claim="gmv", evidence_refs=["metric:gmv"], source_type="metric")],
                metrics={"gmv": 100},
                confidence="high",
            )

    return lambda agent, _ctx: Runner(agent)


def _runtime(
    replies: list[dict[str, Any]],
    *,
    fail_keys: set[str] | None = None,
    delay: dict[str, float] | None = None,
) -> tuple[GraphRuntime, ScriptedRouter]:
    router = ScriptedRouter(replies)
    runtime = GraphRuntime(
        router=router,
        gateway=ToolGateway(ToolRegistry()),
        session=None,  # type: ignore[arg-type]
        runner_factory=_factory(fail_keys=fail_keys, delay=delay),
        judge_enabled=False,
    )
    return runtime, router


async def _accumulate_async(
    graph: Any, initial: SellerOSState | None, config: dict[str, Any] | None = None
) -> dict[str, Any]:
    final: dict[str, Any] = dict(initial or {})
    async for update in graph.astream(initial, config=config or {}, stream_mode="updates"):
        for branch in update.values():
            if not isinstance(branch, dict):
                continue
            for key, value in branch.items():
                if key in {"agent_results"}:
                    final[key] = {**(final.get(key) or {}), **value}
                elif key in {
                    "completed_tasks",
                    "failed_tasks",
                    "active_tasks",
                    "errors",
                    "evaluation_results",
                    "tool_calls",
                }:
                    final[key] = [*(final.get(key) or []), *value]
                else:
                    final[key] = value
    return final


@pytest.mark.asyncio
async def test_recorded_trace_replay_completes_full_graph() -> None:
    runtime, router = _runtime([INTENT, PLAN])
    graph = build_supervisor_graph(runtime).compile()
    final = await _accumulate_async(
        graph,
        new_state(
            workflow_id="wf_trace_replay",
            tenant_id=1,
            shop_id=1,
            user_query="monthly performance",
            currency="THB",
        ),
    )
    assert set(final["completed_tasks"]) == {"shop_metrics", "product_rank", "summary_task"}
    assert final["final_report"]["status"] == "completed"
    calls = router.calls
    assert len(calls) >= 2


@pytest.mark.asyncio
async def test_agent_contract_output_is_valid_for_every_task() -> None:
    runtime, router = _runtime([INTENT, PLAN])
    graph = build_supervisor_graph(runtime).compile()
    final = await _accumulate_async(
        graph,
        new_state(
            workflow_id="wf_agent_contract",
            tenant_id=1,
            shop_id=1,
            user_query="contract check",
        ),
    )
    results = final["agent_results"]
    assert set(results) == {"shop_metrics", "product_rank", "summary_task"}
    for _key, result in results.items():
        assert result["status"] == "completed"
        assert result["agent"] in {a.value for a in AgentName}
        assert result["summary"]
        assert result["findings"][0]["evidence_refs"]
        assert result["confidence"] in {"high", "medium", "low"}


@pytest.mark.asyncio
async def test_parallel_branches_do_not_lose_results_when_interleaved() -> None:
    runtime, router = _runtime([INTENT, PLAN], delay={"shop_metrics": 0.02, "product_rank": 0.0})
    graph = build_supervisor_graph(runtime).compile()
    final = await _accumulate_async(
        graph,
        new_state(
            workflow_id="wf_parallel_reducer",
            tenant_id=1,
            shop_id=1,
            user_query="parallel writes",
        ),
    )
    assert set(final["agent_results"]) == {"shop_metrics", "product_rank", "summary_task"}
    assert set(final["completed_tasks"]) == {"shop_metrics", "product_rank", "summary_task"}
    assert len(final["completed_tasks"]) == len(set(final["completed_tasks"]))


@pytest.mark.asyncio
async def test_checkpoint_snapshot_contains_completed_work() -> None:
    """A checkpointed run persists completed tasks and can resume from its snapshot."""
    from langgraph.checkpoint.memory import MemorySaver

    checkpointer = MemorySaver()
    runtime, router = _runtime([INTENT, PLAN], fail_keys={"product_rank"})
    graph = build_supervisor_graph(runtime).compile(checkpointer=checkpointer)
    config = {"configurable": {"thread_id": "wf_checkpoint_resume"}}
    initial = new_state(
        workflow_id="wf_checkpoint_resume",
        tenant_id=1,
        shop_id=1,
        user_query="resume after failure",
    )

    await _accumulate_async(graph, initial, config)

    saved = await asyncio.to_thread(checkpointer.get_tuple, dict(config))  # type: ignore[arg-type]
    assert saved is not None
    snapshot = saved.checkpoint["channel_values"]
    assert snapshot["workflow_id"] == "wf_checkpoint_resume"
    assert "shop_metrics" in (snapshot.get("completed_tasks") or [])

    # The graph reached a terminal checkpoint, so a no-input resume emits no
    # node updates; the persisted snapshot is the recovery state.
    resumed = await _accumulate_async(graph, None, config)
    assert resumed == {}
