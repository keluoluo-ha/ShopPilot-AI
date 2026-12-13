"""Integration tests: sync idempotency, aggregation correctness, tenant isolation.

Requires the Docker PostgreSQL from `compose.yaml` (marker: integration).
Each test runs under a fresh random tenant id that is cleaned up afterwards.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.integrations.tiktok_shop.fixtures import demo_data
from backend.integrations.tiktok_shop.mock import MockTikTokShopAdapter
from backend.services.metrics.aggregator import aggregate_shop_day, compute_shop_day
from backend.services.sync.service import SyncService
from database.models.ecommerce import Order, OrderItem, Product, ProductSku, Return
from database.models.identity import Shop
from database.models.integration import SyncJob
from database.models.metrics import DailyShopMetrics

pytestmark = pytest.mark.integration


async def _make_shop(session: AsyncSession, tenant_id: int) -> Shop:
    shop = Shop(
        tenant_id=tenant_id,
        platform="tiktok_shop",
        platform_shop_id="demo-shop-th-001",
        name="Demo Shop Thailand",
        market="TH",
        country_code="TH",
        currency="THB",
        timezone="Asia/Bangkok",
        language="th-TH",
    )
    session.add(shop)
    await session.flush()
    return shop


async def _count(session: AsyncSession, model: type[Any], tenant_id: int) -> int:
    stmt = select(func.count()).select_from(model).where(model.tenant_id == tenant_id)
    return (await session.execute(stmt)).scalar_one()


async def test_sync_is_idempotent(db_session: AsyncSession, test_tenant_id: int) -> None:
    shop = await _make_shop(db_session, test_tenant_id)
    await db_session.commit()
    service = SyncService(db_session, MockTikTokShopAdapter(), tenant_id=test_tenant_id, shop=shop)

    first = await service.sync_products()
    second = await service.sync_products()
    expected_products = len(demo_data.generate_products(demo_data.SHOPS[0]))
    assert first.status == second.status == "succeeded"
    assert first.items_synced == second.items_synced == expected_products
    assert await _count(db_session, Product, test_tenant_id) == expected_products
    assert await _count(db_session, ProductSku, test_tenant_id) > 0

    await service.sync_orders()
    orders_after_first = await _count(db_session, Order, test_tenant_id)
    items_after_first = await _count(db_session, OrderItem, test_tenant_id)
    await service.sync_orders()
    assert await _count(db_session, Order, test_tenant_id) == orders_after_first
    assert await _count(db_session, OrderItem, test_tenant_id) == items_after_first


async def test_sync_records_jobs_with_cursor(db_session: AsyncSession, test_tenant_id: int) -> None:
    shop = await _make_shop(db_session, test_tenant_id)
    await db_session.commit()
    service = SyncService(db_session, MockTikTokShopAdapter(), tenant_id=test_tenant_id, shop=shop)
    await service.sync_products()
    jobs = (
        (
            await db_session.execute(
                select(SyncJob).where(
                    SyncJob.tenant_id == test_tenant_id, SyncJob.resource_type == "products"
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(jobs) == 1
    assert jobs[0].status == "succeeded"
    assert jobs[0].items_synced == len(demo_data.generate_products(demo_data.SHOPS[0]))
    assert jobs[0].started_at is not None and jobs[0].finished_at is not None


async def test_returns_synced_after_orders(db_session: AsyncSession, test_tenant_id: int) -> None:
    shop = await _make_shop(db_session, test_tenant_id)
    await db_session.commit()
    service = SyncService(db_session, MockTikTokShopAdapter(), tenant_id=test_tenant_id, shop=shop)
    await service.sync_products()
    await service.sync_orders()
    result = await service.sync_returns()
    assert result.status == "succeeded"
    assert await _count(db_session, Return, test_tenant_id) > 0


async def test_aggregation_matches_raw_recomputation(
    db_session: AsyncSession, test_tenant_id: int
) -> None:
    shop = await _make_shop(db_session, test_tenant_id)
    await db_session.commit()
    service = SyncService(db_session, MockTikTokShopAdapter(), tenant_id=test_tenant_id, shop=shop)
    await service.sync_products()
    await service.sync_orders()
    await service.sync_returns()

    day = date(2026, 11, 10)
    computed = await compute_shop_day(db_session, tenant_id=test_tenant_id, shop=shop, day=day)
    await aggregate_shop_day(db_session, tenant_id=test_tenant_id, shop=shop, day=day)
    await db_session.commit()

    stored = (
        await db_session.execute(
            select(DailyShopMetrics).where(
                DailyShopMetrics.tenant_id == test_tenant_id,
                DailyShopMetrics.metric_date == day,
            )
        )
    ).scalar_one()

    assert stored.gmv_amount == computed["gmv_amount"]
    assert stored.paid_order_count == computed["paid_order_count"]
    assert stored.cancelled_order_count == computed["cancelled_order_count"]
    assert stored.unit_count == computed["unit_count"]
    assert stored.aov_amount == computed["aov_amount"]

    # Re-aggregation upserts instead of duplicating.
    await aggregate_shop_day(db_session, tenant_id=test_tenant_id, shop=shop, day=day)
    await db_session.commit()
    rows = (
        await db_session.execute(
            select(func.count())
            .select_from(DailyShopMetrics)
            .where(DailyShopMetrics.tenant_id == test_tenant_id)
        )
    ).scalar_one()
    assert rows == 1


async def test_tenant_isolation_in_sync_and_metrics(
    db_session: AsyncSession, test_tenant_id: int
) -> None:
    other_tenant = test_tenant_id + 1
    shop_a = await _make_shop(db_session, test_tenant_id)
    shop_b = await _make_shop(db_session, other_tenant)
    await db_session.commit()

    try:
        for tenant_id, shop in ((test_tenant_id, shop_a), (other_tenant, shop_b)):
            service = SyncService(
                db_session, MockTikTokShopAdapter(), tenant_id=tenant_id, shop=shop
            )
            await service.sync_products()
            await service.sync_orders()
            await aggregate_shop_day(
                db_session, tenant_id=tenant_id, shop=shop, day=date(2026, 11, 10)
            )
            await db_session.commit()

        metrics = (
            (
                await db_session.execute(
                    select(DailyShopMetrics).where(
                        DailyShopMetrics.tenant_id.in_([test_tenant_id, other_tenant])
                    )
                )
            )
            .scalars()
            .all()
        )
        assert {m.tenant_id for m in metrics} == {test_tenant_id, other_tenant}

        # Tenant A's aggregation never touches tenant B's rows.
        metric_a = next(m for m in metrics if m.tenant_id == test_tenant_id)
        computed_a = await compute_shop_day(
            db_session, tenant_id=test_tenant_id, shop=shop_a, day=date(2026, 11, 10)
        )
        assert metric_a.gmv_amount == computed_a["gmv_amount"]
    finally:
        for table in (
            "daily_shop_metrics",
            "order_items",
            "orders",
            "product_skus",
            "products",
            "shops",
        ):
            await db_session.execute(
                text(f"DELETE FROM {table} WHERE tenant_id = :t"), {"t": other_tenant}
            )
        await db_session.commit()


async def test_order_items_link_product_and_sku(
    db_session: AsyncSession, test_tenant_id: int
) -> None:
    shop = await _make_shop(db_session, test_tenant_id)
    await db_session.commit()
    service = SyncService(db_session, MockTikTokShopAdapter(), tenant_id=test_tenant_id, shop=shop)
    await service.sync_products()
    await service.sync_orders()
    items = (
        (
            await db_session.execute(
                select(OrderItem).where(OrderItem.tenant_id == test_tenant_id).limit(5)
            )
        )
        .scalars()
        .all()
    )
    assert items
    assert all(item.product_id is not None for item in items)
    assert all(item.sku_id is not None for item in items)


def test_day_bounds_uses_shop_timezone() -> None:
    from datetime import UTC

    from backend.services.metrics.aggregator import day_bounds_utc

    start, end = day_bounds_utc(date(2026, 11, 10), "Asia/Bangkok")
    assert start == datetime(2026, 11, 9, 17, 0, tzinfo=UTC)
    assert end - start == timedelta(days=1)
    _ = Decimal
