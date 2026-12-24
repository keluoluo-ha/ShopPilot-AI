"""Tenant-scoped Finance dashboard preview. No workflow or model is started."""

from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.agents.finance import finance_output
from backend.core.errors import NotFoundError, ValidationError
from backend.orchestration.state import AgentName, TimeRange
from backend.tools.catalog import get_tool_registry
from backend.tools.finance import MAX_DAYS
from backend.tools.gateway import ToolGateway
from backend.tools.registry import ToolContext
from database.models.ecommerce import Product
from database.models.identity import Shop
from database.models.metrics import DailyShopMetrics


async def finance_preview(
    session: AsyncSession, tenant_id: int, shop_id: int | None, start: date | None, end: date | None
) -> dict[str, Any]:
    if (start is None) != (end is None) or (
        start and end and not 0 <= (end - start).days < MAX_DAYS
    ):
        raise ValidationError(f"请提供完整的起止日期，查询范围为 1 至 {MAX_DAYS} 天。")

    m = DailyShopMetrics
    shops = (
        (
            await session.execute(
                select(
                    Shop.id,
                    Shop.name,
                    Shop.market,
                    Shop.currency,
                    Shop.data_source,
                    func.min(m.metric_date).label("first"),
                    func.max(m.metric_date).label("last"),
                )
                .outerjoin(m, (m.shop_id == Shop.id) & (m.tenant_id == Shop.tenant_id))
                .where(Shop.tenant_id == tenant_id)
                .group_by(Shop.id)
                .order_by(Shop.id)
            )
        )
        .mappings()
        .all()
    )
    if shop_id is None and shops:
        shop_id = next((s.id for s in shops if s.last), shops[0].id)
    shop = next((s for s in shops if s.id == shop_id), None)
    if shop is None and shop_id is not None:
        raise NotFoundError("未找到该店铺")
    response: dict[str, Any] = {
        "shops": [dict(s) for s in shops],
        "shop_id": shop_id,
        "series": [],
        "section": None,
    }
    if shop is None or not shop.last:
        return response

    if start is None or end is None:
        end = shop.last
        start = max(shop.first, shop.last - timedelta(days=13))
    period = TimeRange(start=start, end=end)
    context = ToolContext(
        session=session,
        tenant_id=tenant_id,
        shop_id=shop.id,
        agent=AgentName.FINANCE,
        workflow_id="finance_preview",
        task_key="finance_preview",
    )
    gateway = ToolGateway(get_tool_registry())
    results = {}
    for name in ("get_cashflow_risk", "get_fee_breakdown", "get_profit_by_product"):
        args: dict[str, Any] = period.as_dict()
        if name == "get_profit_by_product":
            args["limit"] = 20
        outcome = await gateway.call(name, args, context)
        results[name] = outcome.data if outcome.ok else {}
    output = finance_output(context.task_key, period, results)
    assert output.finance is not None
    if output.finance.products:
        names = dict(
            (
                await session.execute(
                    select(Product.id, Product.title).where(
                        Product.tenant_id == tenant_id,
                        Product.shop_id == shop.id,
                        Product.id.in_([item["product_id"] for item in output.finance.products]),
                    )
                )
            )
            .tuples()
            .all()
        )
        for item in output.finance.products:
            item["title"] = names.get(item["product_id"])
    response["section"] = {
        **output.finance.model_dump(mode="json"),
        "metrics": {k: str(v) for k, v in output.metrics.items()},
    }
    if output.metrics:
        rows = await session.execute(
            select(
                m.metric_date,
                m.gmv_amount,
                m.net_revenue_amount,
                m.refund_amount,
                m.paid_order_count,
            )
            .where(
                m.tenant_id == tenant_id,
                m.shop_id == shop.id,
                m.metric_date.between(start, end),
                m.currency == output.finance.currency,
            )
            .order_by(m.metric_date)
        )
        response["series"] = [
            {
                "date": row.metric_date,
                "gmv": str(row.gmv_amount),
                "net_revenue": str(row.net_revenue_amount),
                "refund_amount": str(row.refund_amount),
                "paid_orders": str(row.paid_order_count),
            }
            for row in rows
        ]
    return response
