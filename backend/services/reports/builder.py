"""Daily report: computes the day's metrics, runs the agent workflow, and
persists a structured report.

Data rules:
- every KPI comes from `daily_shop_metrics` (aggregated from raw orders);
- if a day has no aggregated row, the metric is `unavailable`, never 0;
- alerts are threshold rules from `config/reports.yaml`, evaluated on real
  values only.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.services.reports.config import AlertThresholds
from database.models.ecommerce import Inventory, Product, ProductSku
from database.models.identity import Shop
from database.models.metrics import DailyShopMetrics
from database.models.reports import InsightReport


def _num(value: Decimal | int | None) -> float | str:
    if value is None:
        return "unavailable"
    return float(value)


async def collect_day_metrics(
    session: AsyncSession, *, tenant_id: int, shop: Shop, day: date
) -> dict[str, Any]:
    row = (
        await session.execute(
            select(DailyShopMetrics).where(
                DailyShopMetrics.tenant_id == tenant_id,
                DailyShopMetrics.shop_id == shop.id,
                DailyShopMetrics.metric_date == day,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        # Explicitly unavailable: nothing was aggregated for this day.
        return {
            "date": day.isoformat(),
            "currency": shop.currency,
            "gmv": "unavailable",
            "net_revenue": "unavailable",
            "paid_orders": "unavailable",
            "refund_amount": "unavailable",
            "return_rate": "unavailable",
            "aov": "unavailable",
            "available": False,
        }
    return_rate = (
        float(Decimal(row.refunded_order_count) / Decimal(row.paid_order_count))
        if row.paid_order_count
        else 0.0
    )
    return {
        "date": day.isoformat(),
        "currency": row.currency,
        "gmv": _num(row.gmv_amount),
        "net_revenue": _num(row.net_revenue_amount),
        "paid_orders": row.paid_order_count,
        "refund_amount": _num(row.refund_amount),
        "return_rate": round(return_rate, 4),
        "aov": _num(row.aov_amount),
        "available": True,
    }


async def gmv_baseline(
    session: AsyncSession, *, tenant_id: int, shop: Shop, day: date, window: int = 7
) -> float | None:
    """Average GMV of the previous `window` days; None when there is no data."""
    start = day - timedelta(days=window)
    total = (
        await session.execute(
            select(func.sum(DailyShopMetrics.gmv_amount)).where(
                DailyShopMetrics.tenant_id == tenant_id,
                DailyShopMetrics.shop_id == shop.id,
                DailyShopMetrics.metric_date >= start,
                DailyShopMetrics.metric_date < day,
            )
        )
    ).scalar_one()
    if total is None:
        return None
    return float(total) / window


async def low_stock_count(session: AsyncSession, *, tenant_id: int, shop: Shop) -> int:
    count = (
        await session.execute(
            select(func.count(Inventory.id))
            .join(ProductSku, ProductSku.id == Inventory.sku_id)
            .join(Product, Product.id == ProductSku.product_id)
            .where(
                Inventory.tenant_id == tenant_id,
                Inventory.shop_id == shop.id,
                Inventory.available_quantity <= Inventory.safety_stock,
            )
        )
    ).scalar_one()
    return int(count)


def detect_alerts(
    metrics: dict[str, Any],
    baseline: float | None,
    low_stock: int,
    thresholds: AlertThresholds,
) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    gmv = metrics.get("gmv")
    if isinstance(gmv, float) and baseline and baseline > 0:
        drop = (baseline - gmv) / baseline * 100
        if drop >= thresholds.gmv_drop_pct:
            alerts.append(
                {
                    "type": "gmv_drop",
                    "severity": "high",
                    "message": f"GMV 环比 7 日均值下降 {drop:.1f}%",
                    "value": round(drop, 2),
                }
            )
    rate = metrics.get("return_rate")
    if isinstance(rate, float) and rate * 100 >= thresholds.return_rate_pct:
        alerts.append(
            {
                "type": "return_rate",
                "severity": "medium",
                "message": f"退货率 {rate * 100:.1f}% 超过阈值",
                "value": round(rate, 4),
            }
        )
    if low_stock >= thresholds.low_stock_threshold:
        alerts.append(
            {
                "type": "low_stock",
                "severity": "medium",
                "message": f"{low_stock} 个 SKU 库存低于安全库存",
                "value": low_stock,
            }
        )
    return alerts


def build_report_sections(
    *,
    metrics: dict[str, Any],
    alerts: list[dict[str, Any]],
    agent_sections: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    kpi_rows = [
        {"label": label, "value": metrics.get(key)}
        for label, key in (
            ("GMV", "gmv"),
            ("净收入", "net_revenue"),
            ("有效订单", "paid_orders"),
            ("客单价", "aov"),
            ("退款金额", "refund_amount"),
            ("退货率", "return_rate"),
        )
    ]
    sections: list[dict[str, Any]] = [
        {
            "key": "kpi",
            "title": f"{metrics['date']} 核心指标（{metrics['currency']}）",
            "rows": kpi_rows,
            "data_source": "daily_shop_metrics",
        },
        {
            "key": "alerts",
            "title": "异常预警",
            "alerts": alerts,
        },
    ]
    sections.extend(agent_sections)
    return sections


def summarize(metrics: dict[str, Any], alerts: list[dict[str, Any]]) -> str:
    if not metrics.get("available"):
        return f"{metrics['date']} 没有聚合数据，指标标记为 unavailable。"
    gmv = metrics.get("gmv")
    parts = [f"{metrics['date']} GMV {gmv} {metrics['currency']}"]
    if metrics.get("paid_orders") not in (None, "unavailable"):
        parts.append(f"{metrics['paid_orders']} 个有效订单")
    if alerts:
        parts.append(f"{len(alerts)} 条预警")
    else:
        parts.append("无异常")
    return "，".join(parts) + "。"


def to_model(
    *,
    tenant_id: int,
    shop: Shop,
    report_date: date,
    summary: str,
    sections: list[dict[str, Any]],
    metrics: dict[str, Any],
    evaluation: dict[str, Any] | None,
    workflow_id: str | None,
) -> InsightReport:
    return InsightReport(
        tenant_id=tenant_id,
        report_type="daily",
        report_date=report_date,
        shop_id=shop.id,
        market=shop.market,
        currency=shop.currency,
        status="generated",
        title=f"{shop.name} 日报 {report_date.isoformat()}",
        summary=summary,
        sections=sections,
        metrics=metrics,
        evaluation=evaluation,
        workflow_id=workflow_id,
        data_source=shop.data_source,
    )
