"""Finance-only gateway permissions and trust boundaries."""

from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from backend.agents import build_agent_runner
from backend.orchestration.state import AgentInput, AgentName, RiskLevel, TimeRange
from backend.services.model_router.providers.base import ChatResult, ToolCall
from backend.services.model_router.router import ModelRouter
from backend.tools.catalog import build_default_registry
from backend.tools.gateway import ToolGateway
from backend.tools.registry import ToolContext

TOOLS = {
    "get_settlement_summary",
    "get_fee_breakdown",
    "get_profit_by_product",
    "get_cashflow_risk",
    "analyze_refund_cost",
    "draft_finance_report_section",
}
DATES = {"start": "2026-11-01", "end": "2026-11-01"}


def _context(agent: AgentName = AgentName.FINANCE) -> ToolContext:
    return ToolContext(
        session=AsyncMock(spec=AsyncSession),
        tenant_id=1,
        shop_id=2,
        workflow_id="wf_finance",
        task_key="finance_analysis",
        agent=agent,
    )


async def test_only_finance_can_call_the_six_local_tools() -> None:
    registry = build_default_registry()
    assert {t.spec.name for t in registry.for_agent(AgentName.FINANCE)} == TOOLS
    gateway = ToolGateway(registry)
    for name in TOOLS:
        tool = registry.get(name)
        assert tool.spec.agents == {AgentName.FINANCE}
        assert tool.spec.risk == RiskLevel.L0
        for agent in set(AgentName) - {AgentName.FINANCE}:
            ctx = _context(agent)
            denied = await gateway.call(name, DATES, ctx)
            assert not denied.ok and denied.record and denied.record.status == "denied"
            ctx.session.execute.assert_not_awaited()


@pytest.mark.parametrize(
    "args",
    [
        {},
        {**DATES, "shop_id": 7},
        {**DATES, "tenant_id": 8},
        {**DATES, "currency": "GBP"},
        {**DATES, "unit_cost": 10},
        {**DATES, "metrics": {"profit": 999}},
        {**DATES, "start": "20261101"},
        {**DATES, "start": "2026-02-30"},
        {**DATES, "start": "2026-12-01"},
        {**DATES, "end": "2028-01-01"},
    ],
)
async def test_reject_bad_dates_scope_overrides_and_invented_amounts(args: dict) -> None:
    ctx = _context()
    gateway = ToolGateway(build_default_registry())
    for name in TOOLS:
        result = await gateway.call(name, args, ctx)
        assert not result.ok and result.record and result.record.status == "error"
    ctx.session.execute.assert_not_awaited()


@pytest.mark.parametrize("with_call", [True, False])
async def test_runner_uses_only_verified_tool_amounts(with_call: bool) -> None:
    ctx = _context()
    row = Mock(
        days=1,
        currency="THB",
        gmv=Decimal("120.1000"),
        net_revenue=Decimal("105.0123"),
        refund_amount=Decimal("5.0000"),
        paid_orders=2,
        refunded_orders=1,
    )
    ctx.session.execute.return_value = Mock()
    ctx.session.execute.return_value.all.return_value = [row]
    gateway = ToolGateway(build_default_registry())
    router = AsyncMock(spec=ModelRouter)
    call = ToolCall(
        name="get_settlement_summary", id="test", arguments={**DATES, "start": "2010-01-01"}
    )
    router.chat.return_value = ChatResult(
        provider="fake",
        model="fake",
        content='{"summary":"profit 999","metrics":{"profit":999}}',
        tool_calls=[call] if with_call else [],
    )
    runner = build_agent_runner(ctx.agent, router=router, gateway=gateway, tool_context=ctx)
    output = await runner.run(
        AgentInput(
            workflow_id=ctx.workflow_id,
            tenant_id=ctx.tenant_id,
            shop_id=ctx.shop_id,
            task_key=ctx.task_key,
            description="分析结算",
            market="TH",
            currency="USD",
            time_range=TimeRange(start=date(2026, 11, 1), end=date(2026, 11, 1)),
        )
    )
    assert "999" not in output.model_dump_json() and not output.recommendations
    if with_call:
        assert gateway.audit_log[0].arguments == DATES
        assert output.metrics["net_revenue"] == Decimal("105.0123")
        assert "THB" in output.summary and output.findings[0].evidence_refs
    else:
        assert "unavailable" in output.summary and not output.metrics and not output.findings
