"""Exercise the real financial SQL through the gateway in a rollback-only session."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from backend.orchestration.state import AgentName
from backend.tools.catalog import build_default_registry
from backend.tools.gateway import ToolGateway
from backend.tools.registry import ToolContext
from database.models.metrics import DailyProductMetrics, DailyShopMetrics

pytestmark = pytest.mark.integration
PERIOD = {"start": "2026-11-03", "end": "2026-11-04"}


def _day(ctx: ToolContext, day: int, revenue: str, currency: str = "THB") -> DailyShopMetrics:
    return DailyShopMetrics(
        tenant_id=ctx.tenant_id,
        shop_id=ctx.shop_id,
        metric_date=date(2026, 11, day),
        currency=currency,
        timezone="Asia/Bangkok",
        gmv_amount=Decimal("100.1234"),
        net_revenue_amount=Decimal(revenue),
        refund_amount=Decimal("5.0123"),
        paid_order_count=4,
        refunded_order_count=1 if day >= 3 else 0,
    )


@pytest.fixture
async def context(db_session: AsyncSession, test_tenant_id: int) -> ToolContext:
    return ToolContext(
        session=db_session,
        tenant_id=test_tenant_id,
        shop_id=1234,
        workflow_id="wf_4b",
        agent=AgentName.FINANCE,
        task_key="finance",
        currency="USD",
    )


async def test_finance_totals_risk_and_data_gaps(context: ToolContext) -> None:
    session = context.session
    session.add_all(
        [
            _day(context, 1, "98"),
            _day(context, 2, "97"),
            _day(context, 3, "87.0001"),
            _day(context, 4, "93.1234"),
            _day(replace(context, shop_id=999), 3, "999"),
            _day(replace(context, tenant_id=context.tenant_id + 1), 4, "999"),
        ]
    )
    session.add(
        DailyProductMetrics(
            tenant_id=context.tenant_id,
            shop_id=context.shop_id,
            metric_date=date(2026, 11, 3),
            currency="THB",
            product_id=1,
            net_revenue_amount=Decimal("92.0124"),
            refund_amount=Decimal("5.0123"),
            unit_count=3,
        )
    )
    await session.flush()
    gateway = ToolGateway(build_default_registry())
    results = {}
    for tool in build_default_registry().for_agent(AgentName.FINANCE):
        response = await gateway.call(tool.spec.name, PERIOD, context)
        assert response.ok, response.error
        data = response.data
        assert data["currency"] == "THB"
        assert data["source"] in {"daily_shop_metrics", "daily_product_metrics"}
        assert any("2026-11-03..2026-11-04" in ref for ref in data["evidence_refs"])
        assert data["unavailable"]
        results[tool.spec.name] = data
    assert not session.new and not session.dirty and not session.deleted

    settlement = results["get_settlement_summary"]
    assert settlement["metrics"] == {
        "gmv": "200.2468",
        "net_revenue": "180.1235",
        "refund_amount": "10.0246",
        "paid_orders": 8,
        "refunded_orders": 2,
    }
    assert "settled_amount" in settlement["unavailable"]
    refund = results["analyze_refund_cost"]
    assert refund["metrics"]["refund_rate"] == "0.2500"
    assert "refund_cost" in refund["unavailable"]
    risk = results["get_cashflow_risk"]
    assert risk["metrics"]["net_revenue_change"] == "-14.8765"
    assert risk["metrics"]["previous_refund_rate"] == "0.0000"
    assert len(risk["signals"]) == 2 and len(risk["evidence_refs"]) == 2
    assert "payout_risk" in risk["unavailable"]
    fees = results["get_fee_breakdown"]
    assert not fees["metrics"] and "platform_fee" in fees["unavailable"]
    products = results["get_profit_by_product"]
    assert products["items"] == [
        {
            "product_id": 1,
            "units": 3,
            "revenue_before_refunds": "92.0124",
            "allocated_refund": "5.0123",
        }
    ]
    assert "gross_profit" in products["unavailable"]
    draft = results["draft_finance_report_section"]["draft"]
    assert "180.1235" in draft and "unavailable" in draft and "999" not in draft

    session.add(
        DailyProductMetrics(
            tenant_id=context.tenant_id,
            shop_id=context.shop_id,
            metric_date=date(2026, 11, 4),
            currency="USD",
            product_id=2,
        )
    )
    await session.flush()
    mixed = await gateway.call("get_profit_by_product", {**PERIOD, "limit": 1}, context)
    assert mixed.ok and not mixed.data["items"]
    assert "币种" in mixed.data["unavailable"]["products"]


async def test_no_inferred_totals_or_false_declines(context: ToolContext) -> None:
    session = context.session
    gateway = ToolGateway(build_default_registry())
    for tool in build_default_registry().for_agent(AgentName.FINANCE):
        empty = await gateway.call(tool.spec.name, PERIOD, context)
        assert empty.ok and empty.data["currency"] == "unavailable"
        assert not empty.data["metrics"] and not empty.data["evidence_refs"]
        assert "period" in empty.data["unavailable"]

    session.add(_day(context, 3, "55"))
    await session.flush()
    partial = await gateway.call("get_settlement_summary", PERIOD, context)
    assert not partial.data["metrics"] and "period" in partial.data["unavailable"]

    session.add(_day(context, 4, "64", "USD"))
    await session.flush()
    mixed = await gateway.call("get_settlement_summary", PERIOD, context)
    assert not mixed.data["metrics"] and "currency" in mixed.data["unavailable"]
    one_day = {"start": "2026-11-04", "end": "2026-11-04"}
    risk = await gateway.call("get_cashflow_risk", one_day, context)
    assert "comparison" in risk.data["unavailable"] and not risk.data["signals"]

    zero = _day(context, 5, "0")
    zero.paid_order_count = zero.refunded_order_count = 0
    zero.gmv_amount = zero.refund_amount = Decimal("0")
    session.add(zero)
    await session.flush()
    no_orders = await gateway.call(
        "analyze_refund_cost", {"start": "2026-11-05", "end": "2026-11-05"}, context
    )
    assert "refund_rate" in no_orders.data["unavailable"]
    assert no_orders.data["metrics"]["net_revenue"] == "0.0000"
