"""Finance workflow: bounded tool selection and deterministic report assembly."""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from backend.orchestration.state import (
    AgentName,
    AgentOutput,
    FinanceAnomaly,
    FinanceDetails,
    Finding,
    Recommendation,
    TimeRange,
)

RELATIVE_PERIOD = re.compile(r"本月|上月|上个月|今天|昨天|(?:最近|近)\s*(\d+)\s*天")


def finance_period(query: str, parsed: TimeRange, today: date | None = None) -> TimeRange:
    """Prefer explicit shop-local dates over model guesses, even during an outage."""
    dates = re.findall(r"(?<!\d)(\d{4})(?:-|年)(\d{1,2})(?:-|月)(\d{1,2})(?!\d)日?", query)
    month = re.search(r"(\d{4})年\s*(\d{1,2})月(?!\s*\d)", query)
    relative = RELATIVE_PERIOD.search(query)
    try:
        if len(dates) == 2:
            start, end = (date(*map(int, parts)) for parts in dates)
            return TimeRange(start=start, end=end)
        if len(dates) == 1 and not relative:
            day = date(*map(int, dates[0]))
            return TimeRange(start=day, end=day)
        if month:
            year, number = map(int, month.groups())
            return TimeRange(
                start=date(year, number, 1),
                end=date(year, number, calendar.monthrange(year, number)[1]),
            )
        if relative and today:
            term = relative.group()
            if term == "本月":
                return TimeRange(start=today.replace(day=1), end=today)
            if term in {"上月", "上个月"}:
                end = today.replace(day=1) - timedelta(days=1)
                return TimeRange(start=end.replace(day=1), end=end)
            if relative.group(1):
                days = int(relative.group(1))
                return TimeRange(start=today - timedelta(days=days - 1), end=today)
            day = today - timedelta(days=int(term == "昨天"))
            return TimeRange(start=day, end=day)
    except (ValueError, OverflowError):
        return TimeRange()
    return parsed


def requested_tools(query: str) -> list[str]:
    """Cover explicit financial requests if the planner misses a tool."""
    choices = {
        "get_settlement_summary": r"结算|收入|营收|settlement|revenue|income",
        "get_fee_breakdown": (
            r"费用|平台费|手续费|广告费|物流费|佣金|物流成本|"
            r"\bfees?\b|commission|(?:shipping|logistics) costs?"
        ),
        "get_profit_by_product": r"毛利|利润|profit|margin",
        "analyze_refund_cost": r"退款|refund",
        "get_cashflow_risk": r"现金流|回款|风险|异常|cash[\s-]?flow|risk",
        "draft_finance_report_section": r"报告|报表|report",
    }
    names = [name for name, pattern in choices.items() if re.search(pattern, query, re.I)]
    return names or ["draft_finance_report_section"]


def review_advice(details: FinanceDetails) -> Recommendation:
    gaps = details.unavailable
    if "period" in gaps or "currency" in gaps:
        return Recommendation(
            action="核查店铺币种和日指标覆盖日期", rationale="当前周期无法可靠汇总。"
        )
    if "gross_profit" in gaps:
        return Recommendation(
            action="人工核对商品进货成本和平台账单", rationale="仅凭销售收入无法确认毛利。"
        )
    if "payout_risk" in gaps:
        return Recommendation(
            action="对照回款计划与银行到账流水",
            rationale="经营指标只能提示风险，无法确认实际回款。",
        )
    return Recommendation(
        action="人工核对订单、退款明细和平台账单", rationale="确认统计口径及实际结算金额。"
    )


def _compare(details: FinanceDetails, output: AgentOutput, refs: list[str]) -> None:
    metrics = output.metrics
    if metrics.get("net_revenue_change", Decimal(0)) < 0:
        details.anomalies.append(
            FinanceAnomaly(
                signal="净收入下降",
                reason=(
                    f"上期净收入 {metrics['previous_net_revenue']}，本期 {metrics['net_revenue']}，"
                    f"减少 {abs(metrics['net_revenue_change'])} {details.currency}。"
                    "净收入已扣除退款，具体原因需结合订单和折扣明细核查。"
                ),
                evidence_refs=refs,
            )
        )
        output.recommendations.append(
            Recommendation(
                action="人工核对两期订单、折扣和退款明细", rationale="定位净收入变化的来源。"
            )
        )
    if (
        "previous_refund_rate" in metrics
        and metrics["refund_rate"] > metrics["previous_refund_rate"]
    ):
        details.anomalies.append(
            FinanceAnomaly(
                signal="退款率上升",
                reason=(
                    f"退款订单占比从 {metrics['previous_refund_rate']:.2%} "
                    f"升至 {metrics['refund_rate']:.2%}。本期 {metrics['paid_orders']} 笔有效订单中"
                    f"有 {metrics['refunded_orders']} 笔退款。"
                ),
                evidence_refs=refs,
            )
        )
        output.recommendations.append(
            Recommendation(
                action="人工抽查退款订单及退货原因", rationale="确认退款率上升是否集中在个别商品。"
            )
        )


def finance_output(
    task_key: str, period: TimeRange, results: dict[str, dict[str, Any]]
) -> AgentOutput:
    """No user text, model claims or raw tool errors enter the financial section."""
    details = FinanceDetails(time_range=period)
    output = AgentOutput(
        agent=AgentName.FINANCE,
        task_key=task_key,
        status="completed",
        summary="财务数据 unavailable，未取得可核实的财务指标。",
        confidence="low",
        finance=details,
    )
    if not period.start or not period.end:
        details.unavailable["period"] = "请指定查询的起止日期"
        output.summary = "财务数据 unavailable，请指定查询的起止日期。"
        return output
    if not results:
        details.unavailable["tools"] = "未取得财务工具结果"
        return output

    comparison_refs: list[str] = []
    for name, data in results.items():
        if not data:
            details.unavailable[name] = "工具调用失败，无法核实数据"
            continue
        details.unavailable.update(data.get("unavailable", {}))
        refs = data.get("evidence_refs") or []
        if not refs or not data.get("currency") or data["currency"] == "unavailable":
            if not data.get("unavailable"):
                details.unavailable[name] = "缺少数据来源或币种"
            continue
        if details.currency not in ("unavailable", data["currency"]):
            details.unavailable[name] = "各工具币种不一致，已略过该项"
            continue
        details.currency = data["currency"]
        details.evidence_refs = list(dict.fromkeys([*details.evidence_refs, *refs]))
        output.metrics.update({k: Decimal(str(v)) for k, v in data["metrics"].items()})
        if name == "get_profit_by_product":
            details.products = data["items"]
        if "previous_net_revenue" in data["metrics"]:
            comparison_refs = refs
        output.findings.append(
            Finding(
                claim=data["basis"],
                evidence_refs=refs,
                source_type="tool",
            )
        )

    lines = [f"{period.start} 至 {period.end}（{details.currency}）"]
    metrics = output.metrics
    if metrics:
        output.confidence = "medium"
        lines.append(
            f"有效订单 {metrics['paid_orders']} 笔，GMV {metrics['gmv']}，"
            f"净收入 {metrics['net_revenue']}，退款金额 {metrics['refund_amount']}。"
        )
        if "refund_rate" in metrics:
            lines.append(f"退款订单占比 {metrics['refund_rate']:.2%}。")
    if comparison_refs:
        _compare(details, output, comparison_refs)
        if details.anomalies:
            lines.append("、".join(item.signal for item in details.anomalies) + "。")
        elif "refund_rate_change" not in details.unavailable:
            lines.append("与上个等长周期相比，净收入未下降，退款率未上升。")
    if details.unavailable:
        lines.append("unavailable：" + "、".join(dict.fromkeys(details.unavailable.values())))
    output.summary = "\n".join(lines)
    return output
