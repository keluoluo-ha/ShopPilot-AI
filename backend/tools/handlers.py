"""Concrete tool handlers backed by PostgreSQL.

Every handler is tenant-scoped through `ToolContext` and only reads data.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select

from backend.tools.registry import ToolContext
from database.models.ecommerce import Inventory, Order, Product, ProductSku, Return
from database.models.metrics import DailyProductMetrics, DailyShopMetrics


def _as_date(value: Any) -> date:
    """Coerce ISO date strings (from tool arguments) into real dates for asyncpg."""
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


async def query_metrics(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """Daily shop metrics for a date range, optionally grouped."""
    start = args.get("start")
    end = args.get("end")
    stmt = select(
        DailyShopMetrics.metric_date,
        func.sum(DailyShopMetrics.gmv_amount).label("gmv"),
        func.sum(DailyShopMetrics.net_revenue_amount).label("net_revenue"),
        func.sum(DailyShopMetrics.refund_amount).label("refund"),
        func.sum(DailyShopMetrics.paid_order_count).label("paid_orders"),
        func.sum(DailyShopMetrics.cancelled_order_count).label("cancelled_orders"),
        func.sum(DailyShopMetrics.unit_count).label("units"),
    ).where(
        DailyShopMetrics.tenant_id == context.tenant_id,
        DailyShopMetrics.shop_id == context.shop_id,
    )
    if start:
        stmt = stmt.where(DailyShopMetrics.metric_date >= _as_date(start))
    if end:
        stmt = stmt.where(DailyShopMetrics.metric_date <= _as_date(end))
    stmt = stmt.group_by(DailyShopMetrics.metric_date).order_by(DailyShopMetrics.metric_date)

    rows = (await context.session.execute(stmt)).all()
    items = [
        {
            "date": row.metric_date.isoformat(),
            "gmv": str(row.gmv or 0),
            "net_revenue": str(row.net_revenue or 0),
            "refund": str(row.refund or 0),
            "paid_orders": int(row.paid_orders or 0),
            "cancelled_orders": int(row.cancelled_orders or 0),
            "units": int(row.units or 0),
        }
        for row in rows
    ]
    return {
        "currency": context.currency,
        "days": len(items),
        "items": items,
        "totals": {
            "gmv": str(sum((Decimal(i["gmv"]) for i in items), Decimal(0))),
            "paid_orders": sum(i["paid_orders"] for i in items),
        },
        "source": "daily_shop_metrics",
    }


async def decompose_gmv_change(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """Split GMV change between two windows into orders x AOV."""
    start = args["start"]
    end = args["end"]
    compare_start = args["compare_start"]
    compare_end = args["compare_end"]

    async def window(s: str, e: str) -> dict[str, Decimal]:
        row = (
            await context.session.execute(
                select(
                    func.coalesce(func.sum(DailyShopMetrics.gmv_amount), 0).label("gmv"),
                    func.coalesce(func.sum(DailyShopMetrics.paid_order_count), 0).label("orders"),
                ).where(
                    DailyShopMetrics.tenant_id == context.tenant_id,
                    DailyShopMetrics.shop_id == context.shop_id,
                    DailyShopMetrics.metric_date >= _as_date(s),
                    DailyShopMetrics.metric_date <= _as_date(e),
                )
            )
        ).one()
        gmv = Decimal(row.gmv)
        orders = Decimal(row.orders)
        aov = gmv / orders if orders else Decimal(0)
        return {"gmv": gmv, "orders": orders, "aov": aov}

    current = await window(start, end)
    previous = await window(compare_start, compare_end)
    delta_gmv = current["gmv"] - previous["gmv"]
    delta_orders = current["orders"] - previous["orders"]
    delta_aov = current["aov"] - previous["aov"]
    return {
        "current": {k: str(v) for k, v in current.items()},
        "previous": {k: str(v) for k, v in previous.items()},
        "delta_gmv": str(delta_gmv),
        "order_effect": str(delta_orders * previous["aov"]),
        "aov_effect": str(delta_aov * current["orders"]),
        "currency": context.currency,
        "source": "daily_shop_metrics",
    }


async def detect_anomalies(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """Flag days whose GMV deviates more than `z_threshold` std devs from the mean."""
    threshold = Decimal(str(args.get("z_threshold", 2.0)))
    stmt = (
        select(DailyShopMetrics.metric_date, DailyShopMetrics.gmv_amount)
        .where(
            DailyShopMetrics.tenant_id == context.tenant_id,
            DailyShopMetrics.shop_id == context.shop_id,
        )
        .order_by(DailyShopMetrics.metric_date)
    )
    rows = (await context.session.execute(stmt)).all()
    values = [Decimal(r.gmv_amount) for r in rows]
    if len(values) < 3:
        return {"anomalies": [], "reason": "not enough history", "source": "daily_shop_metrics"}
    mean = sum(values, Decimal(0)) / len(values)
    variance = sum(((v - mean) ** 2 for v in values), Decimal(0)) / len(values)
    std = variance.sqrt()
    anomalies = [
        {
            "date": row.metric_date.isoformat(),
            "gmv": str(value),
            "z_score": str(((value - mean) / std).quantize(Decimal("0.01")) if std else 0),
            "direction": "high" if value > mean else "low",
        }
        for row, value in zip(rows, values, strict=True)
        if std and abs((value - mean) / std) >= threshold
    ]
    return {
        "mean": str(mean.quantize(Decimal("0.01"))),
        "std": str(std.quantize(Decimal("0.01"))),
        "anomalies": anomalies,
        "source": "daily_shop_metrics",
    }


async def get_products(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    limit = min(int(args.get("limit", 10)), 50)
    rows = (
        await context.session.execute(
            select(
                Product.id,
                Product.title,
                Product.status,
                Product.price_amount,
                Product.currency,
                Product.category_id,
            )
            .where(Product.tenant_id == context.tenant_id, Product.shop_id == context.shop_id)
            .order_by(Product.id)
            .limit(limit)
        )
    ).all()
    return {
        "items": [
            {
                "id": r.id,
                "title": r.title,
                "status": r.status,
                "price": str(r.price_amount),
                "currency": r.currency,
                "category": r.category_id,
            }
            for r in rows
        ],
        "source": "products",
    }


async def get_product_detail(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    product_id = int(args["product_id"])
    product = (
        await context.session.execute(
            select(Product).where(
                Product.tenant_id == context.tenant_id,
                Product.shop_id == context.shop_id,
                Product.id == product_id,
            )
        )
    ).scalar_one_or_none()
    if product is None:
        return {"error": f"product {product_id} not found", "source": "products"}
    skus = (
        (
            await context.session.execute(
                select(ProductSku).where(
                    ProductSku.tenant_id == context.tenant_id,
                    ProductSku.product_id == product_id,
                )
            )
        )
        .scalars()
        .all()
    )
    metrics = (
        await context.session.execute(
            select(
                func.coalesce(func.sum(DailyProductMetrics.gmv_amount), 0),
                func.coalesce(func.sum(DailyProductMetrics.unit_count), 0),
                func.coalesce(func.sum(DailyProductMetrics.order_count), 0),
            ).where(
                DailyProductMetrics.tenant_id == context.tenant_id,
                DailyProductMetrics.product_id == product_id,
            )
        )
    ).one()
    return {
        "id": product.id,
        "title": product.title,
        "status": product.status,
        "price": str(product.price_amount),
        "currency": product.currency,
        "category": product.category_id,
        "skus": [
            {
                "id": s.id,
                "external_id": s.external_id,
                "title": s.title,
                "stock": s.stock_quantity,
                "price": str(s.price_amount),
            }
            for s in skus
        ],
        "lifetime": {"gmv": str(metrics[0]), "units": int(metrics[1]), "orders": int(metrics[2])},
        "source": "products",
    }


async def compare_products(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    limit = min(int(args.get("limit", 10)), 50)
    order = args.get("order", "gmv")
    order_col = (
        func.sum(DailyProductMetrics.unit_count)
        if order == "units"
        else func.sum(DailyProductMetrics.gmv_amount)
    )
    rows = (
        await context.session.execute(
            select(
                DailyProductMetrics.product_id,
                Product.title,
                func.sum(DailyProductMetrics.gmv_amount).label("gmv"),
                func.sum(DailyProductMetrics.unit_count).label("units"),
                func.sum(DailyProductMetrics.order_count).label("orders"),
            )
            .join(Product, Product.id == DailyProductMetrics.product_id)
            .where(
                DailyProductMetrics.tenant_id == context.tenant_id,
                DailyProductMetrics.shop_id == context.shop_id,
            )
            .group_by(DailyProductMetrics.product_id, Product.title)
            .order_by(order_col.desc())
            .limit(limit)
        )
    ).all()
    return {
        "order": order,
        "items": [
            {
                "product_id": r.product_id,
                "title": r.title,
                "gmv": str(r.gmv),
                "units": int(r.units),
                "orders": int(r.orders),
            }
            for r in rows
        ],
        "source": "daily_product_metrics",
    }


async def calculate_profit_margin(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    product_id = int(args["product_id"])
    cost = Decimal(str(args["unit_cost"]))
    product = (
        await context.session.execute(
            select(Product).where(
                Product.tenant_id == context.tenant_id,
                Product.shop_id == context.shop_id,
                Product.id == product_id,
            )
        )
    ).scalar_one_or_none()
    if product is None:
        return {"error": f"product {product_id} not found", "source": "products"}
    price = Decimal(product.price_amount)
    margin = price - cost
    margin_pct = (margin / price * 100) if price else Decimal(0)
    return {
        "product_id": product_id,
        "price": str(price),
        "unit_cost": str(cost),
        "margin_amount": str(margin),
        "margin_percent": str(margin_pct.quantize(Decimal("0.01"))),
        "currency": product.currency,
        "source": "products",
    }


async def get_orders(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    limit = min(int(args.get("limit", 20)), 100)
    status = args.get("status")
    stmt = select(
        Order.id,
        Order.external_id,
        Order.status,
        Order.currency,
        Order.original_amount,
        Order.ordered_at_utc,
    ).where(Order.tenant_id == context.tenant_id, Order.shop_id == context.shop_id)
    if status:
        stmt = stmt.where(Order.status == status)
    rows = (
        await context.session.execute(stmt.order_by(Order.ordered_at_utc.desc()).limit(limit))
    ).all()
    return {
        "items": [
            {
                "id": r.id,
                "external_id": r.external_id,
                "status": r.status,
                "currency": r.currency,
                "amount": str(r.original_amount),
                "ordered_at": r.ordered_at_utc.isoformat(),
            }
            for r in rows
        ],
        "source": "orders",
    }


async def get_abnormal_orders(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    rows = (
        await context.session.execute(
            select(
                Order.id,
                Order.external_id,
                Order.status,
                Order.cancel_reason,
                Order.original_amount,
            )
            .where(
                Order.tenant_id == context.tenant_id,
                Order.shop_id == context.shop_id,
                Order.status.in_(("CANCELLED", "REFUNDED")),
            )
            .order_by(Order.id.desc())
            .limit(50)
        )
    ).all()
    return {
        "items": [
            {
                "id": r.id,
                "external_id": r.external_id,
                "status": r.status,
                "cancel_reason": r.cancel_reason,
                "amount": str(r.original_amount),
            }
            for r in rows
        ],
        "source": "orders",
    }


async def get_inventory(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    rows = (
        await context.session.execute(
            select(
                Inventory.sku_id,
                ProductSku.title,
                Inventory.available_quantity,
                Inventory.reserved_quantity,
                Inventory.warehouse_code,
            )
            .join(ProductSku, ProductSku.id == Inventory.sku_id)
            .where(Inventory.tenant_id == context.tenant_id, Inventory.shop_id == context.shop_id)
            .order_by(Inventory.available_quantity)
            .limit(100)
        )
    ).all()
    return {
        "items": [
            {
                "sku_id": r.sku_id,
                "title": r.title,
                "available": r.available_quantity,
                "reserved": r.reserved_quantity,
                "warehouse": r.warehouse_code,
            }
            for r in rows
        ],
        "source": "inventory",
    }


async def get_low_stock_products(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    threshold = int(args.get("threshold", 10))
    rows = (
        await context.session.execute(
            select(
                ProductSku.id,
                ProductSku.title,
                Inventory.available_quantity,
                Inventory.safety_stock,
            )
            .join(Inventory, Inventory.sku_id == ProductSku.id)
            .where(
                Inventory.tenant_id == context.tenant_id,
                Inventory.shop_id == context.shop_id,
                Inventory.available_quantity <= Inventory.safety_stock + threshold,
            )
            .order_by(Inventory.available_quantity)
            .limit(50)
        )
    ).all()
    return {
        "threshold": threshold,
        "items": [
            {
                "sku_id": r.id,
                "title": r.title,
                "available": r.available_quantity,
                "safety_stock": r.safety_stock,
            }
            for r in rows
        ],
        "source": "inventory",
    }


async def get_returns(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    rows = (
        await context.session.execute(
            select(
                Return.id,
                Return.external_id,
                Return.status,
                Return.reason,
                Return.refund_amount,
                Return.currency,
            )
            .where(Return.tenant_id == context.tenant_id)
            .order_by(Return.id.desc())
            .limit(50)
        )
    ).all()
    return {
        "items": [
            {
                "id": r.id,
                "external_id": r.external_id,
                "status": r.status,
                "reason": r.reason,
                "refund": str(r.refund_amount),
                "currency": r.currency,
            }
            for r in rows
        ],
        "source": "returns",
    }


async def get_shipping_status(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    # Shipping carrier data is not synced yet; report that instead of inventing it.
    rows = (
        await context.session.execute(
            select(Order.status, func.count())
            .where(Order.tenant_id == context.tenant_id, Order.shop_id == context.shop_id)
            .group_by(Order.status)
        )
    ).all()
    return {
        "order_status_counts": {r[0]: r[1] for r in rows},
        "note": "Carrier tracking is not synced; only order status is available.",
        "source": "orders",
    }


async def search_web(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """Web search through the configured SearchProvider (mock without a key)."""
    from backend.integrations.search.factory import get_search_provider

    query = str(args["query"])
    count = min(int(args.get("count", 5)), 10)
    results = await get_search_provider().search(query, count=count)
    return {
        "query": query,
        "provider": get_search_provider().name,
        "results": [r.model_dump() for r in results],
        "source": "public_web",
    }


async def get_category_trends(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    rows = (
        await context.session.execute(
            select(
                Product.category_id,
                func.sum(DailyProductMetrics.gmv_amount).label("gmv"),
                func.sum(DailyProductMetrics.unit_count).label("units"),
            )
            .join(Product, Product.id == DailyProductMetrics.product_id)
            .where(
                DailyProductMetrics.tenant_id == context.tenant_id,
                DailyProductMetrics.shop_id == context.shop_id,
            )
            .group_by(Product.category_id)
            .order_by(func.sum(DailyProductMetrics.gmv_amount).desc())
        )
    ).all()
    return {
        "categories": [
            {"category": r.category_id, "gmv": str(r.gmv), "units": int(r.units)} for r in rows
        ],
        "source": "daily_product_metrics",
    }


async def get_competitor_info(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return {
        "available": False,
        "reason": "Competitor data provider (Kalodata/FastMoss) is not configured.",
        "source": "none",
    }


async def search_knowledge(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """Search the tenant's active PostgreSQL handbook chunks (Analytics only)."""
    from backend.services.knowledge import search_knowledge_chunks

    query = str(args["query"]).strip()
    limit = min(int(args.get("limit", 5)), 10)
    results = await search_knowledge_chunks(
        context.session, tenant_id=context.tenant_id, query=query, limit=limit
    )
    return {
        "query": query,
        "items": results,
        "evidence_refs": [r["evidence_ref"] for r in results],
        "available": bool(results),
        "source": "postgresql:knowledge_chunks",
    }


async def get_product_content_inputs(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """Verified product facts used by content, influencer and ads agents."""
    limit = min(int(args.get("limit", 5)), 20)
    rows = (
        await context.session.execute(
            select(
                Product.id,
                Product.title,
                Product.category_id,
                Product.price_amount,
                Product.currency,
                func.coalesce(func.sum(DailyProductMetrics.gmv_amount), 0).label("gmv"),
                func.coalesce(func.sum(DailyProductMetrics.unit_count), 0).label("units"),
            )
            .outerjoin(
                DailyProductMetrics,
                DailyProductMetrics.product_id == Product.id,
            )
            .where(Product.tenant_id == context.tenant_id, Product.shop_id == context.shop_id)
            .group_by(
                Product.id,
                Product.title,
                Product.category_id,
                Product.price_amount,
                Product.currency,
            )
            .order_by(func.coalesce(func.sum(DailyProductMetrics.gmv_amount), 0).desc())
            .limit(limit)
        )
    ).all()
    return {
        "items": [
            {
                "product_id": r.id,
                "title": r.title,
                "category": r.category_id,
                "price": str(r.price_amount),
                "currency": r.currency,
                "gmv": str(r.gmv),
                "units": int(r.units),
            }
            for r in rows
        ],
        "source": "products,daily_product_metrics",
    }


VIRAL_PATTERNS = {
    "15": ["3s hook", "single selling point", "demonstration", "CTA"],
    "30": ["3s hook", "problem", "two selling points", "proof shot", "CTA"],
    "60": ["3s hook", "problem", "three selling points", "comparison", "CTA"],
}


async def analyze_viral_pattern(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    seconds = str(args.get("duration_seconds", 30))
    beats = VIRAL_PATTERNS.get(seconds, VIRAL_PATTERNS["30"])
    return {
        "duration_seconds": int(seconds),
        "beats": beats,
        "note": "Mock pattern library; no external video data was queried.",
        "source": "mock_viral_patterns",
    }


async def generate_script(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    seconds = str(args.get("duration_seconds", 30))
    product_id = args.get("product_id")
    focus = str(args.get("focus", "核心卖点")).strip()[:120]
    beats = VIRAL_PATTERNS.get(seconds, VIRAL_PATTERNS["30"])
    return {
        "product_id": product_id,
        "duration_seconds": int(seconds),
        "focus": focus,
        "script": " / ".join(f"{i + 1}. {beat}" for i, beat in enumerate(beats)),
        "hook": beats[0],
        "cta": beats[-1],
        "note": "Mock deterministic script; verify product claims before publishing.",
        "source": "mock_script_generator",
    }


async def generate_storyboard(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    seconds = str(args.get("duration_seconds", 30))
    beats = VIRAL_PATTERNS.get(seconds, VIRAL_PATTERNS["30"])
    per_scene = max(2, int(seconds) // len(beats))
    return {
        "duration_seconds": int(seconds),
        "scenes": [
            {
                "scene": i + 1,
                "beat": beat,
                "duration_seconds": per_scene,
                "visual": f"Mock visual for {beat}",
                "caption": beat,
                "audio": f"口播：{beat}",
            }
            for i, beat in enumerate(beats)
        ],
        "source": "mock_storyboard_generator",
    }


async def suggest_influencer_angle(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    category = str(args.get("category", "general"))
    return {
        "category": category,
        "suggestions": [
            {
                "creator_type": "垂直测评达人",
                "angle": f"围绕 {category} 做真实使用场景测评",
                "priority": "high",
                "evidence_refs": [f"category:{category}"],
            },
            {
                "creator_type": "生活方式达人",
                "angle": "短视频场景植入与对比展示",
                "priority": "medium",
                "evidence_refs": [f"category:{category}"],
            },
        ],
        "note": "Mock creator suggestions; no specific creator or follower data was queried.",
        "source": "mock_influencer_planner",
    }


async def generate_ad_creative(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    product_id = args.get("product_id")
    focus = str(args.get("focus", "核心卖点")).strip()[:120]
    return {
        "product_id": product_id,
        "titles": [f"{focus}｜值得试试", f"发现好物：{focus}"],
        "hooks": [f"3 秒看懂：{focus}"],
        "angles": [focus, "使用场景", "价格与价值感"],
        "risks": ["不要使用未经核实的销量或效果承诺", "发布前核对价格与库存"],
        "source": "mock_ad_creative",
    }


__all__ = [
    "search_knowledge",
    "query_metrics",
    "decompose_gmv_change",
    "detect_anomalies",
    "get_products",
    "get_product_detail",
    "compare_products",
    "calculate_profit_margin",
    "get_orders",
    "get_abnormal_orders",
    "get_inventory",
    "get_low_stock_products",
    "get_shipping_status",
    "get_returns",
    "search_web",
    "get_category_trends",
    "get_competitor_info",
    "get_product_content_inputs",
    "analyze_viral_pattern",
    "generate_script",
    "generate_storyboard",
    "suggest_influencer_angle",
    "generate_ad_creative",
]
