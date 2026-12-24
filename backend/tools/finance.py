"""Read-only financial tools. Order-date metrics are not platform payout records."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select

from backend.tools.registry import ToolContext
from database.models.metrics import DailyProductMetrics, DailyShopMetrics

MAX_DAYS = 366
MISSING = "unavailable"
FEE_GAPS = {
    "platform_fee": "缺少平台费用明细",
    "commission": "缺少佣金记录",
    "shipping_cost": "缺少物流成本记录",
}
PROFIT_GAPS = {
    "gross_profit": "缺少商品进货成本，无法计算毛利或排名",
    "profit_margin": "缺少商品进货成本",
}


@dataclass(frozen=True)
class Period:
    start: date
    end: date

    @classmethod
    def parse(cls, args: dict[str, Any]) -> Period:
        period = cls(date.fromisoformat(args["start"]), date.fromisoformat(args["end"]))
        if not 1 <= period.days <= MAX_DAYS:
            raise ValueError(f"Expected start <= end and at most {MAX_DAYS} days")
        return period

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def previous(self) -> Period | None:
        if self.start.toordinal() <= self.days:
            return None
        return Period(self.start - timedelta(days=self.days), self.start - timedelta(days=1))

    def reference(self, ctx: ToolContext, source: str, currency: str) -> str:
        return (
            f"{source}:tenant={ctx.tenant_id}:shop={ctx.shop_id}:"
            f"{self.start}..{self.end}:{currency}"
        )


async def _shop(ctx: ToolContext, period: Period) -> dict[str, Any]:
    """Reject incomplete periods and mixed currencies before exposing totals."""
    m = DailyShopMetrics
    stmt = (
        select(
            m.currency,
            func.count().label("days"),
            func.sum(m.gmv_amount).label("gmv"),
            func.sum(m.net_revenue_amount).label("net_revenue"),
            func.sum(m.refund_amount).label("refund_amount"),
            func.sum(m.paid_order_count).label("paid_orders"),
            func.sum(m.refunded_order_count).label("refunded_orders"),
        )
        .where(
            m.tenant_id == ctx.tenant_id,
            m.shop_id == ctx.shop_id,
            m.metric_date.between(period.start, period.end),
        )
        .group_by(m.currency)
    )
    rows = (await ctx.session.execute(stmt)).all()
    result: dict[str, Any] = {
        "source": m.__tablename__,
        "start": period.start.isoformat(),
        "end": period.end.isoformat(),
        "currency": MISSING,
        "evidence_refs": [],
        "metrics": {},
        "unavailable": {},
    }
    if not rows:
        result["unavailable"]["period"] = "所选日期无店铺日指标"
    elif len(rows) != 1 or not rows[0].currency:
        result["unavailable"]["currency"] = "币种缺失或不一致，无法合计"
    else:
        row = rows[0]
        result["currency"] = row.currency
        result["evidence_refs"] = [period.reference(ctx, m.__tablename__, row.currency)]
        if row.days != period.days:
            result["unavailable"]["period"] = "店铺日指标不完整，无法计算整段合计"
        else:
            result["metrics"] = {
                "gmv": str(row.gmv),
                "net_revenue": str(row.net_revenue),
                "refund_amount": str(row.refund_amount),
                "paid_orders": row.paid_orders,
                "refunded_orders": row.refunded_orders,
            }
    return result


async def get_settlement_summary(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    result = await _shop(ctx, Period.parse(args))
    result["basis"] = "按店铺当地下单日汇总，净收入已扣折扣和退款。实际结算金额需平台账单。"
    result["unavailable"]["settled_amount"] = "缺少平台结算单"
    return result


async def get_fee_breakdown(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    result = await _shop(ctx, Period.parse(args))
    result["metrics"] = {}
    result["unavailable"].update(FEE_GAPS)
    result["basis"] = "日指标未拆分费用，不能用 GMV 与净收入之差推算费用。"
    return result


async def get_profit_by_product(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    period = Period.parse(args)
    result = await _shop(ctx, period)
    result["metrics"] = {}
    result["items"] = []
    result["unavailable"].update(PROFIT_GAPS)
    result["basis"] = "按商品 ID 展示退款前收入。退款按订单内不同商品均摊，仅供参考。"
    if result["currency"] == MISSING or "period" in result["unavailable"]:
        return result

    p = DailyProductMetrics
    # Check all groups, including products outside the displayed page.
    stmt = (
        select(
            p.product_id,
            func.min(func.min(p.currency)).over().label("min_currency"),
            func.max(func.max(p.currency)).over().label("max_currency"),
            func.sum(p.net_revenue_amount).label("revenue"),
            func.sum(p.refund_amount).label("refund"),
            func.sum(p.unit_count).label("units"),
        )
        .where(
            p.tenant_id == ctx.tenant_id,
            p.shop_id == ctx.shop_id,
            p.metric_date.between(period.start, period.end),
        )
        .group_by(p.product_id)
        .order_by(p.product_id)
        .limit(args.get("limit", 10))
    )
    rows = (await ctx.session.execute(stmt)).all()
    if not rows:
        result["unavailable"]["products"] = "无商品日指标"
        return result
    if rows[0].min_currency != result["currency"] or rows[0].max_currency != result["currency"]:
        result["unavailable"]["products"] = "商品与店铺币种不一致，无法合计"
        return result
    result["source"] = p.__tablename__
    result["evidence_refs"].append(period.reference(ctx, p.__tablename__, result["currency"]))
    result["items"] = [
        {
            "product_id": row.product_id,
            "units": row.units,
            "revenue_before_refunds": str(row.revenue),
            "allocated_refund": str(row.refund),
        }
        for row in rows
    ]
    return result


def _add_refund_metrics(result: dict[str, Any]) -> None:
    metrics = result["metrics"]
    result["unavailable"]["refund_cost"] = "仅有退款金额，缺少退货运费及处理成本"
    if not metrics:
        return
    if metrics["paid_orders"]:
        rate = Decimal(metrics["refunded_orders"]) / metrics["paid_orders"]
        metrics["refund_rate"] = str(rate.quantize(Decimal("0.0001")))
    else:
        result["unavailable"]["refund_rate"] = "有效订单数为零"


async def analyze_refund_cost(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    result = await _shop(ctx, Period.parse(args))
    _add_refund_metrics(result)
    result["basis"] = "退款率为退款订单数除以有效订单数。退款金额已计入净收入。"
    return result


async def get_cashflow_risk(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    period = Period.parse(args)
    result = await _shop(ctx, period)
    _add_refund_metrics(result)
    result["basis"] = "比较相邻等长周期的经营指标。净收入已扣退款，实际现金流需回款记录。"
    result["signals"] = []
    result["unavailable"]["payout_risk"] = "缺少回款计划及实际到账记录"
    metrics = result["metrics"]
    if not metrics:
        return result
    previous = period.previous()
    prior = await _shop(ctx, previous) if previous else None
    if not prior or not prior["metrics"] or prior["currency"] != result["currency"]:
        result["unavailable"]["comparison"] = "缺少完整、同币种的上一周期"
        return result
    _add_refund_metrics(prior)
    result["evidence_refs"].extend(prior["evidence_refs"])
    old = prior["metrics"]
    metrics["previous_net_revenue"] = old["net_revenue"]
    delta = Decimal(metrics["net_revenue"]) - Decimal(old["net_revenue"])
    metrics["net_revenue_change"] = str(delta)
    if delta < 0:
        result["signals"].append("净收入较上一周期下降")
    if "refund_rate" in old and "refund_rate" in metrics:
        metrics["previous_refund_rate"] = old["refund_rate"]
        if Decimal(metrics["refund_rate"]) > Decimal(old["refund_rate"]):
            result["signals"].append("退款订单占比较上一周期上升")
    else:
        result["unavailable"]["refund_rate_change"] = "存在有效订单数为零的周期"
    return result


async def draft_finance_report_section(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """Build a local draft from database metrics only, never model-supplied amounts."""
    result = await get_cashflow_risk(ctx, args)
    result["unavailable"].update(FEE_GAPS)
    result["unavailable"].update(PROFIT_GAPS)
    result["unavailable"]["settled_amount"] = "缺少平台结算单"
    metrics = result["metrics"]
    lines = [f"财务分析草稿（{result['start']} 至 {result['end']}）"]
    if metrics:
        lines.append(
            f"币种 {result['currency']}，有效订单 {metrics['paid_orders']} 笔，"
            f"GMV {metrics['gmv']}，净收入 {metrics['net_revenue']}，"
            f"退款金额 {metrics['refund_amount']}。"
        )
        lines.extend(result["signals"])
    lines.append(result["basis"])
    lines.append("unavailable：" + "、".join(dict.fromkeys(result["unavailable"].values())))
    result["draft"] = "\n".join(lines)
    return result
