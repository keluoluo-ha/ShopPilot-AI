"""Phase 3E: end-to-end acceptance checks for Growth Studio workflows.

The benchmark harness covers scripted multi-agent orchestration. This module
adds the two integration boundaries the benchmark cannot observe by itself:
real content-workflow routing/SSE events and the mock video job state machine.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from backend.evaluation.harness import ScriptedRouter
from backend.evaluation.models import BenchmarkCase
from backend.orchestration.state import new_state
from backend.orchestration.supervisor import GraphRuntime, build_supervisor_graph
from backend.services.content.jobs import ContentJobService
from backend.tools.gateway import ToolGateway


class _EventSink:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def __call__(self, event: str, payload: dict[str, Any]) -> None:
        self.events.append({"event": event, "payload": payload})


def _growth_case() -> BenchmarkCase:
    plan = {
        "reasoning": "phase 3e growth package",
        "tasks": [
            {
                "task_key": "content_script",
                "agent": "content",
                "description": "create script",
                "dependencies": [],
                "critical": True,
            },
            {
                "task_key": "influencer_angles",
                "agent": "influencer",
                "description": "suggest creator angles",
                "dependencies": [],
                "critical": False,
            },
            {
                "task_key": "ad_creative",
                "agent": "ads",
                "description": "create ad creative",
                "dependencies": [],
                "critical": False,
            },
        ],
    }
    intent = {
        "task_type": "growth_package",
        "entities": {},
        "time_range": {"start": None, "end": None},
        "confidence": 0.95,
    }
    output = {
        "output": {
            "summary": "3s hook / two selling points / proof shot / CTA",
            "findings": [
                {
                    "claim": "Mock creative output with product evidence",
                    "evidence_refs": ["tool:generate_script", "product:1"],
                    "source_type": "tool",
                }
            ],
            "metrics": {"duration_seconds": "30"},
            "recommendations": [],
            "confidence": "high",
        },
        "tool_calls": [],
    }
    return BenchmarkCase(
        id="bm-p3e-live",
        name="Phase 3E live routing",
        category="content_generation",
        query="给商品 1 生成视频脚本、达人角度和广告素材",
        intent=intent,
        plan=plan,
        agent_outputs={
            "content_script": output,
            "influencer_angles": output,
            "ad_creative": output,
        },
        expected={},  # type: ignore[arg-type] - only used for event emission here
    )


@pytest.mark.asyncio
async def test_phase3_agents_are_visible_in_workflow_events() -> None:
    """Growth workflow emits plan/task/evaluation events for all three agents."""
    case = _growth_case()
    sink = _EventSink()
    router = ScriptedRouter(case)
    runtime = GraphRuntime(
        router=router,  # type: ignore[arg-type]
        gateway=ToolGateway.__new__(ToolGateway),
        session=None,  # type: ignore[arg-type]
        runner_factory=None,
        judge_enabled=True,
        max_replans=2,
        event_sink=sink,
    )
    graph = build_supervisor_graph(runtime).compile()
    initial = new_state(
        workflow_id="wf_p3e_live",
        tenant_id=1,
        shop_id=1,
        user_query=case.query,
    )
    async for _ in graph.astream(initial, stream_mode="updates"):
        pass

    names = [event["event"] for event in sink.events]
    assert "intent_parsed" in names
    assert "plan_created" in names
    started_agents = {
        event["payload"]["agent"]
        for event in sink.events
        if event["event"] == "task_started"
    }
    assert {"content", "influencer", "ads"}.issubset(started_agents)
    assert names.count("task_started") == len(started_agents)
    assert names.count("task_finished") >= 3


class _InstantProvider:
    name = "test-mock"

    async def render(self, request: Any) -> Any:
        from backend.integrations.video import VideoRenderResult

        return VideoRenderResult(
            provider=self.name,
            status="completed",
            artifact_url=f"mock://video/{request.job_id}",
            detail="phase 3e mock render complete",
        )


@pytest.mark.asyncio
async def test_mock_video_job_complete_state_chain(monkeypatch: pytest.MonkeyPatch) -> None:
    """Queued -> rendering -> completed is replayable as content-job events."""
    store: dict[str, str] = {}

    class FakeRedis:
        async def get(self, key: str) -> str | None:
            return store.get(key)

        async def set(self, key: str, value: str, ex: int | None = None) -> None:
            store[key] = value

        def scan_iter(self, match: str):  # type: ignore[no-untyped-def]
            return iter([])

    monkeypatch.setattr("backend.services.content.jobs.get_redis", lambda: FakeRedis())
    service = ContentJobService(_InstantProvider())
    job = await service.create_job(
        tenant_id=1,
        script="3s hook / two selling points / CTA",
        storyboard=[{"scene": 1}, {"scene": 2}, {"scene": 3}, {"scene": 4}],
        duration_seconds=30,
        product_id=1,
        market="TH",
        currency="THB",
    )
    for _ in range(50):
        current = await service.get_job(tenant_id=1, job_id=job["job_id"])
        if current and current["status"] == "completed":
            break
        await asyncio.sleep(0.02)
    assert current is not None and current["status"] == "completed"
    events = await service.events(tenant_id=1, job_id=job["job_id"])
    statuses = [event["event_type"] for event in events]
    assert statuses[0] == "queued"
    assert "rendering" in statuses
    assert statuses[-1] == "completed"
    streamed = [
        event_type
        async for event_type, _ in service.stream(tenant_id=1, job_id=job["job_id"])
    ]
    assert streamed == statuses
