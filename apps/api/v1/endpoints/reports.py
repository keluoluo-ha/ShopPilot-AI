"""Report endpoints: list, detail, on-demand generation and notification.

Daily reports are normally created by Celery Beat (Phase 1E). These endpoints
let the dashboard list them, trigger one manually, and resend notifications.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.v1.endpoints.auth import get_tenant_id
from backend.core.db import get_session
from backend.core.response import ApiResponse
from backend.integrations.notifications.factory import get_notifier
from backend.orchestration.engine import WorkflowEngine
from backend.services.model_router.factory import get_model_router
from backend.services.reports.service import ReportService
from backend.tools.catalog import get_tool_registry
from backend.tools.gateway import ToolGateway

router = APIRouter(prefix="/reports", tags=["reports"])


class GenerateReportRequest(BaseModel):
    market: str = Field(default="TH", min_length=2, max_length=16)
    shop_id: int | None = None
    day: date | None = None
    run_agents: bool = True
    notify: bool = False


def _serialize(report: Any) -> dict[str, Any]:
    return {
        "id": report.id,
        "report_type": report.report_type,
        "report_date": report.report_date.isoformat(),
        "shop_id": report.shop_id,
        "market": report.market,
        "currency": report.currency,
        "status": report.status,
        "title": report.title,
        "summary": report.summary,
        "sections": report.sections,
        "metrics": report.metrics,
        "evaluation": report.evaluation,
        "workflow_id": report.workflow_id,
        "data_source": report.data_source,
        "generated_at": report.generated_at.isoformat() if report.generated_at else None,
    }


@router.get("")
async def list_reports(
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
    limit: int = Query(default=20, ge=1, le=100),
) -> ApiResponse[list[dict[str, Any]]]:
    reports = await ReportService(session, notifier=get_notifier()).list_reports(
        tenant_id, limit=limit
    )
    return ApiResponse.ok([_serialize(r) for r in reports])


@router.post("/generate")
async def generate_report(
    payload: GenerateReportRequest,
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[dict[str, Any]]:
    service = ReportService(session, notifier=get_notifier())
    shop = await service.get_shop(tenant_id, market=payload.market, shop_id=payload.shop_id)
    engine = (
        WorkflowEngine(
            session=session,
            router=get_model_router(),
            gateway=ToolGateway(get_tool_registry()),
            judge_enabled=False,
        )
        if payload.run_agents
        else None
    )
    report = await service.generate_daily(
        tenant_id=tenant_id,
        shop=shop,
        day=payload.day or date.today() - timedelta(days=1),
        engine=engine,
    )
    delivery = await service.notify(report) if payload.notify else None
    await session.commit()
    return ApiResponse.ok(
        {
            "report": _serialize(report),
            "notification": None
            if delivery is None
            else {"status": delivery.status, "provider_mode": delivery.provider_mode},
        }
    )


@router.get("/{report_id}")
async def get_report(
    report_id: int,
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[dict[str, Any]]:
    report = await ReportService(session, notifier=get_notifier()).get_report(
        tenant_id, report_id
    )
    return ApiResponse.ok(_serialize(report))


@router.post("/{report_id}/notify")
async def notify_report(
    report_id: int,
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
    message_type: str = Query(default="card", pattern="^(text|card)$"),
) -> ApiResponse[dict[str, Any]]:
    service = ReportService(session, notifier=get_notifier())
    report = await service.get_report(tenant_id, report_id)
    delivery = await service.notify(report, message_type=message_type)
    await session.commit()
    return ApiResponse.ok(
        {
            "delivery_id": delivery.id,
            "status": delivery.status,
            "provider_mode": delivery.provider_mode,
        }
    )
