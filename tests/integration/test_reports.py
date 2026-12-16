"""Integration tests: daily report generation and notification persistence.

Uses the real PostgreSQL tables with a synthetic tenant and a mock notifier.
No LLM is required: the deterministic KPI/alert sections are the focus here.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from backend.integrations.notifications.provider import MockNotifier
from backend.services.reports.config import AlertThresholds
from backend.services.reports.service import ReportService
from database.models.identity import Shop
from database.models.metrics import DailyShopMetrics
from database.models.reports import InsightReport, NotificationDelivery


async def _create_shop(session, tenant_id: int) -> Shop:  # type: ignore[no-untyped-def]
    shop = Shop(
        tenant_id=tenant_id,
        platform="tiktok_shop",
        platform_shop_id=f"report-{tenant_id}",
        name="Report Shop",
        market="TH",
        country_code="TH",
        currency="THB",
        timezone="Asia/Bangkok",
        language="th",
        data_source="demo",
    )
    session.add(shop)
    await session.flush()
    return shop


@pytest.mark.asyncio
async def test_report_persists_unavailable_metrics_and_mock_notification(
    db_session, test_tenant_id: int
) -> None:
    shop = await _create_shop(db_session, test_tenant_id)
    notifier = MockNotifier()
    service = ReportService(db_session, notifier=notifier)
    day = date(2026, 12, 15)

    report = await service.generate_daily(
        tenant_id=test_tenant_id, shop=shop, day=day, engine=None
    )
    assert report.metrics["gmv"] == "unavailable"
    assert report.metrics["paid_orders"] == "unavailable"
    assert "unavailable" in report.summary
    sections = report.sections
    kpi = next(s for s in sections if s["key"] == "kpi")
    assert all(row["value"] == "unavailable" for row in kpi["rows"])

    delivery = await service.notify(report, message_type="text")
    await db_session.commit()
    assert delivery.status == "sent"
    assert delivery.provider_mode == "mock"
    assert len(notifier.sent) == 1

    stored = (
        await db_session.execute(
            select(InsightReport).where(
                InsightReport.tenant_id == test_tenant_id, InsightReport.id == report.id
            )
        )
    ).scalar_one()
    assert stored.metrics == report.metrics
    deliveries = (
        (
            await db_session.execute(
                select(NotificationDelivery).where(
                    NotificationDelivery.tenant_id == test_tenant_id,
                    NotificationDelivery.report_id == report.id,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(deliveries) == 1
    assert deliveries[0].payload["msg_type"] == "text"


@pytest.mark.asyncio
async def test_report_uses_real_aggregated_metrics_and_flags_drop(
    db_session, test_tenant_id: int
) -> None:
    shop = await _create_shop(db_session, test_tenant_id)
    day = date(2026, 12, 15)
    values = [(8, 1000), (7, 1000), (6, 1000), (5, 1000), (4, 1000),
              (3, 1000), (2, 1000), (1, 1000), (0, 100)]
    for offset, gmv in values:
        db_session.add(
            DailyShopMetrics(
                tenant_id=test_tenant_id,
                shop_id=shop.id,
                metric_date=day - timedelta(days=offset),
                timezone=shop.timezone,
                currency=shop.currency,
                paid_order_count=10,
                cancelled_order_count=0,
                refunded_order_count=0,
                unit_count=10,
                gmv_amount=Decimal(gmv),
                refund_amount=Decimal(0),
                net_revenue_amount=Decimal(gmv),
                aov_amount=Decimal(100),
            )
        )
    await db_session.flush()

    service = ReportService(
        db_session,
        notifier=MockNotifier(),
        thresholds=AlertThresholds(gmv_drop_pct=30, return_rate_pct=10, low_stock_threshold=5),
    )
    report = await service.generate_daily(
        tenant_id=test_tenant_id, shop=shop, day=day, engine=None
    )
    await db_session.commit()
    assert report.metrics["gmv"] == 100.0
    alert_section = next(s for s in report.sections if s["key"] == "alerts")
    alert_types = {a["type"] for a in alert_section["alerts"]}
    assert "gmv_drop" in alert_types
