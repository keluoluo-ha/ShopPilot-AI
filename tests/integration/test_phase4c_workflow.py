"""Exercise the published HTTP routes with PostgreSQL and no paid model calls."""

import asyncio
import json
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.main import create_app
from apps.api.v1.endpoints import workflows
from backend.services.model_router.router import ModelRouter
from database.models.metrics import DailyShopMetrics

pytestmark = pytest.mark.integration
PATH = "/api/v1/workflows"


@pytest.mark.parametrize("with_rows", [True, False])
async def test_finance_http_timeline_trace_and_report(
    db_session: AsyncSession, test_tenant_id: int, monkeypatch: pytest.MonkeyPatch, with_rows: bool
) -> None:
    # Require the offline fallback to recover dates, agent and tools from the request.
    router = AsyncMock(spec=ModelRouter)
    router.chat.side_effect = RuntimeError("offline")
    monkeypatch.setattr(workflows, "get_model_router", lambda: router)
    monkeypatch.setattr(workflows, "SSE_POLL_SECONDS", 0.02)
    if with_rows:
        for day, net, refunded in [(1, "92.0000", 1), (2, "70.1234", 2)]:
            db_session.add(
                DailyShopMetrics(
                    tenant_id=test_tenant_id,
                    shop_id=42,
                    currency="THB",
                    timezone="Asia/Bangkok",
                    metric_date=date(2026, 11, day),
                    gmv_amount=Decimal("100"),
                    net_revenue_amount=Decimal(net),
                    refund_amount=Decimal("100") - Decimal(net),
                    paid_order_count=4,
                    refunded_order_count=refunded,
                )
            )
        await db_session.commit()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()),
        base_url="http://test",
        headers={"X-Tenant-ID": str(test_tenant_id)},
    ) as client:
        response = await client.post(
            PATH,
            json={
                "shop_id": 42,
                "currency": "USD",
                "query": "分析 2026-11-02 的结算、退款成本和现金流风险，生成财务报告",
            },
        )
        response.raise_for_status()
        workflow_id = response.json()["data"]["workflow_id"]
        path = f"{PATH}/{workflow_id}"
        events = await asyncio.wait_for(client.get(path + "/events"), timeout=12)
        assert events.headers["content-type"].startswith("text/event-stream")
        names = [line[7:] for line in events.text.splitlines() if line.startswith("event: ")]
        assert names == [
            "intent_parsed",
            "plan_created",
            "task_started",
            "task_finished",
            "aggregated",
            "evaluated",
            "report_ready",
            "stream_end",
        ]
        payloads = [
            json.loads(line[6:]) for line in events.text.splitlines() if line.startswith("data: ")
        ]
        assert payloads[0]["payload"]["task_type"] == "finance_analysis"
        assert payloads[2]["payload"]["agent"] == payloads[3]["payload"]["agent"] == "finance"
        assert payloads[3]["payload"]["status"] == "completed"
        replay = await client.get(path + "/events?after=6")
        assert "event: report_ready" in replay.text and "event: task_started" not in replay.text
        trace = (await client.get(path + "/trace")).json()["data"]
        snapshot = (await client.get(path + "/snapshot")).json()["data"]
        assert snapshot["tasks"][0]["agent"] == "finance"
        assert snapshot["final_report"] == trace["final_report"]
        assert trace["timeline"] == payloads[:-1]
        assert trace["agent_runs"][0]["agent"] == "finance"
        assert trace["evaluations"][0]["task_completed"]
        assert trace["evaluations"][0]["business_logic_valid"]
        assert not trace["evaluations"][0]["should_replan"]
        assert {call["tool"] for call in trace["tool_calls"]} == {
            "get_settlement_summary",
            "analyze_refund_cost",
            "get_cashflow_risk",
            "draft_finance_report_section",
        }
        assert all(
            call["agent"] == "finance" and call["status"] == "ok" for call in trace["tool_calls"]
        )
        (section,) = trace["final_report"]["sections"]
        assert section["agent"] == "finance" and section["read_only"]
        assert section["recommendations"] and "actions" not in section
        assert "payout_risk" in section["unavailable"] and "unavailable" in section["summary"]
        if with_rows:
            assert section["currency"] == "THB" and "USD" not in section["summary"]
            assert section["metrics"]["net_revenue"] == "70.1234"
            assert section["metrics"]["net_revenue_change"] == "-21.8766"
            assert {a["signal"] for a in section["anomalies"]} == {"净收入下降", "退款率上升"}
            assert all(a["reason"] and a["evidence_refs"] for a in section["anomalies"])
            refs = {ref for c in trace["tool_calls"] for ref in c["evidence_refs"]}
            assert len(refs) == 2 and set(section["evidence_refs"]) == refs
        else:
            assert not section["metrics"] and not section["anomalies"]
            assert not section["evidence_refs"] and "period" in section["unavailable"]
            assert (
                "finance_analysis.period"
                in trace["final_report"]["evaluation"]["missing_information"]
            )
        for suffix in ("/events", "/trace", "/snapshot"):
            other = await client.get(
                path + suffix, headers={"X-Tenant-ID": str(test_tenant_id + 1)}
            )
            assert other.status_code == 404
