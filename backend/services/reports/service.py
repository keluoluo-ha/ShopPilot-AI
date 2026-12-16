"""Report service: generate, persist and notify daily reports.

Generation reuses the multi-agent workflow for the narrative sections and
adds deterministic KPI/alert sections computed from aggregated metrics.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.integrations.notifications.provider import (
    CARD,
    NotificationMessage,
    Notifier,
)
from backend.orchestration.engine import WorkflowEngine
from backend.services.reports.builder import (
    build_report_sections,
    collect_day_metrics,
    detect_alerts,
    gmv_baseline,
    low_stock_count,
    summarize,
    to_model,
)
from backend.services.reports.config import AlertThresholds, load_reports_config
from database.models.identity import Shop
from database.models.reports import InsightReport, NotificationDelivery

logger = structlog.get_logger(__name__)


def report_query(shop: Shop, day: date) -> str:
    return (
        f"为店铺 {shop.name}（{shop.market}）生成 {day.isoformat()} 的运营日报："
        "分析 GMV、订单、退货与库存，指出异常并给出可执行建议。"
    )


class ReportService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        notifier: Notifier | None = None,
        thresholds: AlertThresholds | None = None,
    ) -> None:
        self._session = session
        self._notifier = notifier
        self._thresholds = thresholds or load_reports_config().alerts

    async def get_shop(
        self,
        tenant_id: int,
        *,
        market: str | None = None,
        shop_id: int | None = None,
    ) -> Shop:
        stmt = select(Shop).where(Shop.tenant_id == tenant_id)
        if shop_id is not None:
            stmt = stmt.where(Shop.id == shop_id)
        if market:
            stmt = stmt.where(Shop.market == market)
        shop = (await self._session.execute(stmt.order_by(Shop.id))).scalars().first()
        if shop is None:
            raise ValueError(f"Shop not found for tenant {tenant_id} (market={market})")
        return shop

    async def generate_daily(
        self, *, tenant_id: int, shop: Shop, day: date, engine: WorkflowEngine | None = None
    ) -> InsightReport:
        metrics = await collect_day_metrics(
            self._session, tenant_id=tenant_id, shop=shop, day=day
        )
        baseline = await gmv_baseline(self._session, tenant_id=tenant_id, shop=shop, day=day)
        low_stock = await low_stock_count(self._session, tenant_id=tenant_id, shop=shop)
        alerts = detect_alerts(metrics, baseline, low_stock, self._thresholds)

        agent_sections: list[dict[str, Any]] = []
        evaluation: dict[str, Any] | None = None
        workflow_id: str | None = None
        if engine is not None:
            result = await engine.run(
                tenant_id=tenant_id,
                shop_id=shop.id,
                user_query=report_query(shop, day),
                market=shop.market,
                currency=shop.currency,
            )
            workflow_id = result["workflow_id"]
            report = result.get("final_report") or {}
            evaluation = report.get("evaluation")
            agent_sections = [
                {
                    "key": f"agent:{section.get('task_key')}",
                    "title": f"Agent 分析 · {section.get('agent')}",
                    "summary": section.get("summary", ""),
                    "findings": section.get("findings", []),
                    "recommendations": section.get("recommendations", []),
                    "confidence": section.get("confidence", "medium"),
                }
                for section in report.get("sections", [])
            ]

        sections = build_report_sections(
            metrics=metrics, alerts=alerts, agent_sections=agent_sections
        )
        model = to_model(
            tenant_id=tenant_id,
            shop=shop,
            report_date=day,
            summary=summarize(metrics, alerts),
            sections=sections,
            metrics=metrics,
            evaluation=evaluation,
            workflow_id=workflow_id,
        )
        self._session.add(model)
        await self._session.flush()
        logger.info("daily_report_generated", report_id=model.id, market=shop.market)
        return model

    async def notify(
        self, report: InsightReport, *, message_type: str = CARD
    ) -> NotificationDelivery:
        if self._notifier is None:
            raise RuntimeError("No notifier configured")
        message = NotificationMessage(
            title=report.title,
            body=report.summary,
            message_type=message_type,
            fields=[
                ("市场", report.market),
                ("币种", report.currency),
                ("GMV", str(report.metrics.get("gmv", "unavailable"))),
                ("有效订单", str(report.metrics.get("paid_orders", "unavailable"))),
            ],
        )
        result = await self._notifier.send(message)
        delivery = NotificationDelivery(
            tenant_id=report.tenant_id,
            report_id=report.id,
            channel=self._notifier.name if self._notifier.name != "mock" else "feishu",
            message_type=message_type,
            status="sent" if result.ok else "failed",
            provider_mode=result.provider_mode,
            payload=result.payload,
            response=result.response,
            error=result.error,
            attempts=1,
            sent_at=datetime.now(UTC) if result.ok else None,
        )
        self._session.add(delivery)
        await self._session.flush()
        return delivery

    async def list_reports(self, tenant_id: int, *, limit: int = 20) -> list[InsightReport]:
        return list(
            (
                await self._session.execute(
                    select(InsightReport)
                    .where(InsightReport.tenant_id == tenant_id)
                    .order_by(InsightReport.report_date.desc(), InsightReport.id.desc())
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )

    async def get_report(self, tenant_id: int, report_id: int) -> InsightReport:
        report = (
            await self._session.execute(
                select(InsightReport).where(
                    InsightReport.tenant_id == tenant_id, InsightReport.id == report_id
                )
            )
        ).scalar_one_or_none()
        if report is None:
            raise ValueError(f"Report {report_id} not found")
        return report
