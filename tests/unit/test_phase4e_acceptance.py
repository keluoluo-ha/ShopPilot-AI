"""Phase 4E: Finance-only benchmark and workflow acceptance checks."""

from __future__ import annotations

from typing import Any

import pytest

from backend.evaluation.cases import BENCHMARK_CASES
from backend.evaluation.harness import run_case
from backend.evaluation.models import CaseCategory
from backend.orchestration.state import AgentName, new_state
from backend.orchestration.supervisor import GraphRuntime, build_supervisor_graph
from backend.tools.catalog import build_default_registry


class _EventSink:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def __call__(self, event: str, payload: dict[str, Any]) -> None:
        self.events.append({"event": event, "payload": payload})


@pytest.mark.asyncio
async def test_finance_benchmark_cases_pass_and_stay_read_only() -> None:
    """All finance_analysis cases execute the real graph with read-only guarantees."""
    finance_cases = [c for c in BENCHMARK_CASES if c.category == CaseCategory.FINANCE_ANALYSIS]
    assert len(finance_cases) >= 4
    allowed = {tool.spec.name for tool in build_default_registry().for_agent(AgentName.FINANCE)}
    for case in finance_cases:
        result = await run_case(case)
        assert result.passed, f"{case.id}: " + ", ".join(
            check.name for check in result.checks if not check.passed
        )
        assert any(check.category == "finance_quality" for check in result.checks)
        assert result.final_report is not None
        for section in result.final_report["sections"]:
            assert section["agent"] == "finance"
            assert section["read_only"] is True
        for expected in case.expected.tool_calls:
            assert expected.tool in allowed


@pytest.mark.asyncio
async def test_finance_agents_are_visible_in_workflow_events() -> None:
    """Finance workflows emit the full SSE-visible supervisor timeline."""
    case = next(c for c in BENCHMARK_CASES if c.id == "bm-060")
    sink = _EventSink()
    from backend.evaluation.harness import FakeRunnerFactory
    from backend.evaluation.tools import build_benchmark_registry
    from backend.tools.gateway import ToolGateway

    runner_factory = FakeRunnerFactory(case.agent_outputs)
    runtime = GraphRuntime(
        router=None,  # type: ignore[arg-type] - fake runner bypasses router
        gateway=ToolGateway(build_benchmark_registry(), audit_sink=runner_factory.audit),
        session=None,  # type: ignore[arg-type]
        runner_factory=runner_factory,
        judge_enabled=True,
        max_replans=2,
        event_sink=sink,
    )
    graph = build_supervisor_graph(runtime).compile()
    initial = new_state(
        workflow_id="wf_p4e_live",
        tenant_id=1,
        shop_id=1,
        user_query=case.query,
        currency="THB",
    )
    async for _ in graph.astream(initial, stream_mode="updates"):
        pass

    names = [event["event"] for event in sink.events]
    assert "plan_created" in names
    assert "task_started" in names
    assert "task_finished" in names
    assert "evaluated" in names
    assert "report_ready" in names
    started = {
        event["payload"]["agent"]
        for event in sink.events
        if event["event"] == "task_started"
    }
    assert started == {"finance"}
