"""The dashboard reads the same financial data without starting paid workflows."""

from datetime import date, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.main import create_app
from database.models.identity import Shop
from database.models.metrics import DailyShopMetrics
from database.models.workflow import WorkflowRun

pytestmark = pytest.mark.integration
PATH = "/api/v1/metrics/finance"


async def test_preview_defaults_scope_gaps_and_dates(
    db_session: AsyncSession, test_tenant_id: int
) -> None:
    shop = Shop(
        tenant_id=test_tenant_id,
        platform="tiktok_shop",
        platform_shop_id=f"finance-{test_tenant_id}",
        market="VN",
        name="Preview VN",
        currency="VND",
        timezone="Asia/Ho_Chi_Minh",
        country_code="VN",
        language="vi",
    )
    db_session.add(shop)
    await db_session.flush()
    for i in range(28):
        db_session.add(
            DailyShopMetrics(
                tenant_id=test_tenant_id,
                shop_id=shop.id,
                currency=shop.currency,
                timezone=shop.timezone,
                metric_date=date(2026, 11, 1) + timedelta(days=i),
                gmv_amount=Decimal("111.1234"),
                net_revenue_amount=Decimal("90.1000"),
                refund_amount=Decimal("10.0000"),
                paid_order_count=10,
                refunded_order_count=1,
            )
        )
    await db_session.commit()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()),
        base_url="http://test",
        headers={"X-Tenant-ID": str(test_tenant_id)},
    ) as client:
        response = await client.get(PATH)
        response.raise_for_status()
        preview = response.json()["data"]
        assert preview["shop_id"] == shop.id and len(preview["shops"]) == 1
        assert preview["shops"][0]["market"] == "VN"
        assert len(preview["series"]) == 14
        assert preview["series"][0]["date"] == "2026-11-15"
        assert preview["series"][-1]["date"] == "2026-11-28"
        section = preview["section"]
        assert section["currency"] == "VND" and section["read_only"]
        assert section["metrics"]["net_revenue"] == "1261.4000"
        assert section["metrics"]["previous_net_revenue"] == "1261.4000"
        assert section["metrics"]["refund_rate"] == "0.1000"
        assert section["metrics"]["paid_orders"] == "140"
        assert "gross_profit" in section["unavailable"] and "platform_fee" in section["unavailable"]
        assert not section["products"]
        day = await client.get(
            PATH,
            params={
                "shop_id": shop.id,
                "start": "2026-11-03",
                "end": "2026-11-03",
            },
        )
        assert day.json()["data"]["section"]["metrics"]["net_revenue"] == "90.1000"
        missing = (
            await client.get(PATH, params={"start": "2026-11-28", "end": "2026-11-29"})
        ).json()["data"]
        assert not missing["series"] and "period" in missing["section"]["unavailable"]
        for params in [
            {"start": "2026-01-01"},
            {"start": "2026-11-03", "end": "2026-11-01"},
            {"start": "2025-01-01", "end": "2026-12-31"},
        ]:
            assert (await client.get(PATH, params=params)).status_code == 422
        denied = await client.get(
            PATH, params={"shop_id": shop.id}, headers={"X-Tenant-ID": str(test_tenant_id + 1)}
        )
        assert denied.status_code == 404
    assert (
        await db_session.scalar(select(WorkflowRun).where(WorkflowRun.tenant_id == test_tenant_id))
        is None
    )
