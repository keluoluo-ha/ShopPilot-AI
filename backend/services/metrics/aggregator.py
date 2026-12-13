"""Daily aggregation from raw orders/items/returns into metric tables.

Rules:
- `metric_date` is the order date in the shop's local timezone.
- Completed (non-cancelled) orders contribute to GMV, units and net revenue.
- The result must equal a recomputation from raw data: tests compare both.
- Rows are upserted (unique on tenant + shop + date), so re-running is safe.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models.ecommerce import Order, OrderItem, Return
from database.models.identity import Shop
from database.models.metrics import DailyProductMetrics, DailyShopMetrics

ZERO = Decimal("0")


def day_bounds_utc(day: date, tz_name: str) -> tuple[datetime, datetime]:
    tz = ZoneInfo(tz_name)
    start = datetime.combine(day, time.min, tzinfo=tz)
    end = start + timedelta(days=1)
    return start.astimezone(ZoneInfo("UTC")), end.astimezone(ZoneInfo("UTC"))


async def compute_shop_day(
    session: AsyncSession, *, tenant_id: int, shop: Shop, day: date
) -> dict[str, Any]:
    """Pure computation (no writes) - used by aggregation and by tests."""
    start, end = day_bounds_utc(day, shop.timezone)
    orders = (
        (
            await session.execute(
                select(Order).where(
                    Order.tenant_id == tenant_id,
                    Order.shop_id == shop.id,
                    Order.ordered_at_utc >= start,
                    Order.ordered_at_utc < end,
                )
            )
        )
        .scalars()
        .all()
    )

    order_ids = [o.id for o in orders]
    items = (
        (
            await session.execute(
                select(OrderItem).where(
                    OrderItem.tenant_id == tenant_id, OrderItem.order_id.in_(order_ids)
                )
            )
        )
        .scalars()
        .all()
        if order_ids
        else []
    )
    returns = (
        (
            await session.execute(
                select(Return).where(Return.tenant_id == tenant_id, Return.order_id.in_(order_ids))
            )
        )
        .scalars()
        .all()
        if order_ids
        else []
    )

    items_by_order: dict[int, list[OrderItem]] = defaultdict(list)
    for item in items:
        items_by_order[item.order_id].append(item)
    refund_by_order: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for ret in returns:
        refund_by_order[ret.order_id] += ret.refund_amount

    paid_orders = cancelled = refunded = 0
    units = 0
    gmv = revenue = refunds = ZERO
    product_stats: dict[int, dict[str, Any]] = defaultdict(
        lambda: {
            "order_count": 0,
            "unit_count": 0,
            "gmv_amount": ZERO,
            "refund_amount": ZERO,
            "net_revenue_amount": ZERO,
        }
    )

    for order in orders:
        order_items = items_by_order.get(order.id, [])
        if order.status == "CANCELLED":
            cancelled += 1
            continue
        paid_orders += 1
        order_gmv = sum((i.item_gmv_amount for i in order_items), ZERO)
        order_revenue = sum((i.item_revenue_amount for i in order_items), ZERO)
        order_units = sum(i.quantity for i in order_items)
        order_refund = refund_by_order.get(order.id, ZERO)
        if order.status == "REFUNDED" or order_refund > 0:
            refunded += 1
        gmv += order_gmv
        revenue += order_revenue
        refunds += order_refund
        units += order_units
        seen_products: set[int] = set()
        for item in order_items:
            if item.product_id is None:
                continue
            stats = product_stats[item.product_id]
            if item.product_id not in seen_products:
                stats["order_count"] += 1
                seen_products.add(item.product_id)
            stats["unit_count"] += item.quantity
            stats["gmv_amount"] += item.item_gmv_amount
            stats["net_revenue_amount"] += item.item_revenue_amount
        share = order_refund / len(seen_products) if seen_products else ZERO
        for product_id in seen_products:
            product_stats[product_id]["refund_amount"] += share

    aov = (gmv / paid_orders).quantize(Decimal("0.0001")) if paid_orders else ZERO
    return {
        "metric_date": day,
        "timezone": shop.timezone,
        "currency": shop.currency,
        "paid_order_count": paid_orders,
        "cancelled_order_count": cancelled,
        "refunded_order_count": refunded,
        "unit_count": units,
        "gmv_amount": gmv,
        "refund_amount": refunds,
        "net_revenue_amount": revenue - refunds,
        "aov_amount": aov,
        "products": dict(product_stats),
    }


async def aggregate_shop_day(
    session: AsyncSession, *, tenant_id: int, shop: Shop, day: date
) -> dict[str, Any]:
    computed = await compute_shop_day(session, tenant_id=tenant_id, shop=shop, day=day)
    products = computed.pop("products")

    shop_row = (
        await session.execute(
            select(DailyShopMetrics).where(
                DailyShopMetrics.tenant_id == tenant_id,
                DailyShopMetrics.shop_id == shop.id,
                DailyShopMetrics.metric_date == day,
            )
        )
    ).scalar_one_or_none()
    if shop_row is None:
        session.add(DailyShopMetrics(tenant_id=tenant_id, shop_id=shop.id, **computed))
    else:
        for key, value in computed.items():
            setattr(shop_row, key, value)

    for product_id, stats in products.items():
        row = (
            await session.execute(
                select(DailyProductMetrics).where(
                    DailyProductMetrics.tenant_id == tenant_id,
                    DailyProductMetrics.shop_id == shop.id,
                    DailyProductMetrics.product_id == product_id,
                    DailyProductMetrics.metric_date == day,
                )
            )
        ).scalar_one_or_none()
        values = {"currency": shop.currency, **stats}
        if row is None:
            session.add(
                DailyProductMetrics(
                    tenant_id=tenant_id,
                    shop_id=shop.id,
                    product_id=product_id,
                    metric_date=day,
                    **values,
                )
            )
        else:
            for key, value in values.items():
                setattr(row, key, value)

    await session.flush()
    return {"shop_id": shop.id, "metric_date": day.isoformat(), "products": len(products)}


async def aggregate_range(
    session: AsyncSession, *, tenant_id: int, shop: Shop, start: date, end: date
) -> int:
    days = 0
    current = start
    while current <= end:
        await aggregate_shop_day(session, tenant_id=tenant_id, shop=shop, day=current)
        days += 1
        current += timedelta(days=1)
    return days
