"""Handbook knowledge: chunking, Analytics exclusivity, routing, benchmark."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.core.config import get_settings
from backend.evaluation.cases import BENCHMARK_CASES
from backend.evaluation.harness import run_case
from backend.evaluation.models import CaseCategory
from backend.orchestration.state import AgentName
from backend.services.knowledge import chunk_markdown, evidence_ref, tokenize_query
from backend.tools.catalog import build_default_registry
from backend.tools.registry import ToolContext


@pytest.fixture(scope="module")
def handbook_text() -> str:
    return Path(get_settings().handbook_path).read_text(encoding="utf-8")


def test_chunking_preserves_lines_sections_and_evidence(handbook_text: str) -> None:
    chunks = chunk_markdown(handbook_text)
    assert len(chunks) >= 20
    for i, chunk in enumerate(chunks):
        assert chunk.chunk_index == i
        assert chunk.start_line >= 1
        assert chunk.end_line >= chunk.start_line
        assert chunk.content.strip()
    refs = {evidence_ref("TK运营手册.md", c.start_line, c.end_line) for c in chunks}
    text = "\n".join(c.content for c in chunks)
    assert "30天内一般免仓储费" in text
    assert "次月" not in text  # handbook wording kept verbatim below instead
    assert "第二个月10号集中计算" in text
    month_chunk = next(c for c in chunks if "拒收" in c.content and "退货处理费" in c.content)
    assert evidence_ref("TK运营手册.md", month_chunk.start_line, month_chunk.end_line) in refs
    assert month_chunk.section_path.endswith("单月利润")


def test_tokenize_query_cjk_bigrams() -> None:
    terms = tokenize_query("海外仓仓储费用")
    assert "仓储" in terms
    assert "费用" in terms
    assert tokenize_query("GMV") == ["gmv"]


def test_search_knowledge_is_analytics_exclusive() -> None:
    registry = build_default_registry()
    spec = registry.get("search_knowledge").spec
    assert spec.agents == {AgentName.ANALYTICS}
    assert str(spec.risk) == "L0"
    analytics_tools = {t.spec.name for t in registry.for_agent(AgentName.ANALYTICS)}
    assert "search_knowledge" in analytics_tools
    for agent in AgentName:
        if agent is AgentName.ANALYTICS:
            continue
        names = {t.spec.name for t in registry.for_agent(agent)}
        assert "search_knowledge" not in names, agent


@pytest.mark.asyncio
async def test_benchmark_search_handler_finds_warehouse_rule() -> None:
    from backend.evaluation.tools import search_knowledge

    context = ToolContext(
        session=None,  # type: ignore[arg-type]
        tenant_id=1,
        shop_id=1,
        workflow_id="wf-test",
        task_key="handbook_lookup",
        agent=AgentName.ANALYTICS,
    )
    result = await search_knowledge(
        context, {"query": "海外仓仓储费用超过多少天收费", "limit": 5}
    )
    assert result["available"] is True
    assert result["items"]
    top_refs = " ".join(result["evidence_refs"])
    assert "knowledge:TK运营手册.md:L" in top_refs
    assert any("30天" in item["content"] for item in result["items"])
    assert result["source"] == "benchmark_handbook_markdown"


@pytest.mark.asyncio
async def test_handbook_benchmark_cases_pass() -> None:
    cases = [c for c in BENCHMARK_CASES if c.category == CaseCategory.HANDBOOK_KNOWLEDGE]
    assert [c.id for c in cases] == ["bm-064", "bm-065", "bm-066", "bm-067", "bm-068"]
    for case in cases:
        result = await run_case(case)
        assert result.passed, f"{case.id}: " + ", ".join(
            check.name for check in result.checks if not check.passed
        )
        assert any(check.category == "knowledge_quality" for check in result.checks)
        report = result.final_report or {}
        for section in report.get("sections", []):
            assert section["agent"] == "analytics"


@pytest.mark.asyncio
async def test_handbook_workflow_events_visible() -> None:
    from backend.evaluation.harness import ScriptedRouter
    from backend.evaluation.tools import build_benchmark_registry
    from backend.orchestration.state import new_state
    from backend.orchestration.supervisor import GraphRuntime, build_supervisor_graph
    from backend.tools.gateway import ToolGateway
    from tests.unit.test_phase4e_acceptance import _EventSink  # noqa: PLC2701

    case = next(c for c in BENCHMARK_CASES if c.id == "bm-064")
    sink = _EventSink()
    runtime = GraphRuntime(
        router=ScriptedRouter(case),  # type: ignore[arg-type]
        gateway=ToolGateway(build_benchmark_registry()),
        session=None,  # type: ignore[arg-type]
        judge_enabled=True,
        max_replans=2,
        event_sink=sink,
    )
    graph = build_supervisor_graph(runtime).compile()
    initial = new_state(
        workflow_id="wf_handbook_live",
        tenant_id=1,
        shop_id=1,
        user_query=case.query,
        currency="THB",
    )
    async for _ in graph.astream(initial, stream_mode="updates"):
        pass
    names = [e["event"] for e in sink.events]
    for expected in ("plan_created", "task_started", "task_finished", "evaluated", "report_ready"):
        assert expected in names
    started = {
        e["payload"]["agent"] for e in sink.events if e["event"] == "task_started"
    }
    assert started == {"analytics"}
