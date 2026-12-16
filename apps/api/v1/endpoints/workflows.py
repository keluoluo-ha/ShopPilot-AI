"""Workflow endpoints: start, stream (SSE), trace, resume and cancel.

`POST /workflows` starts a run and returns its id. `GET /workflows/{id}/events`
replays the persisted event timeline as Server-Sent Events; `GET
/workflows/{id}/trace` returns the full timeline with agent runs, tool calls
and evaluation history for the Agent Workspace UI.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.v1.endpoints.auth import get_tenant_id
from backend.core.db import get_session
from backend.core.response import ApiResponse
from backend.orchestration.engine import WorkflowEngine
from backend.services.model_router.factory import get_model_router
from backend.services.workflows.service import WorkflowService
from backend.tools.catalog import get_tool_registry
from backend.tools.gateway import ToolGateway

router = APIRouter(prefix="/workflows", tags=["workflows"])


class StartWorkflowRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    shop_id: int = Field(ge=1)
    market: str = "TH"
    currency: str = "THB"


def _engine(session: AsyncSession) -> WorkflowEngine:
    return WorkflowEngine(
        session=session,
        router=get_model_router(),
        gateway=ToolGateway(get_tool_registry()),
    )


@router.post("")
async def start_workflow(
    payload: StartWorkflowRequest,
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[dict[str, Any]]:
    result = await _engine(session).run(
        tenant_id=tenant_id,
        shop_id=payload.shop_id,
        user_query=payload.query,
        market=payload.market,
        currency=payload.currency,
    )
    await session.commit()
    return ApiResponse.ok(result)


@router.get("")
async def list_workflows(
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
    limit: int = Query(default=20, ge=1, le=100),
) -> ApiResponse[list[dict[str, Any]]]:
    runs = await WorkflowService(session).list_runs(tenant_id, limit=limit)
    return ApiResponse.ok(
        [
            {
                "workflow_id": run.workflow_id,
                "status": run.status,
                "query": run.user_query,
                "replan_count": run.replan_count,
                "started_at": run.started_at,
                "finished_at": run.finished_at,
                "has_report": run.final_report is not None,
            }
            for run in runs
        ]
    )


@router.get("/{workflow_id}")
async def get_workflow(
    workflow_id: str,
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[dict[str, Any]]:
    run = await WorkflowService(session).get_run(tenant_id, workflow_id)
    return ApiResponse.ok(
        {
            "workflow_id": run.workflow_id,
            "status": run.status,
            "query": run.user_query,
            "replan_count": run.replan_count,
            "final_report": run.final_report,
        }
    )


@router.get("/{workflow_id}/trace")
async def get_trace(
    workflow_id: str,
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[dict[str, Any]]:
    return ApiResponse.ok(await WorkflowService(session).build_trace(tenant_id, workflow_id))


@router.get("/{workflow_id}/events")
async def stream_events(
    workflow_id: str,
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
    after: int = Query(default=0, ge=0),
) -> StreamingResponse:
    service = WorkflowService(session)
    await service.get_run(tenant_id, workflow_id)  # 404 before streaming starts
    events = await service.list_events(tenant_id, workflow_id)

    async def generator() -> AsyncIterator[str]:
        for event in events:
            if event.sequence <= after:
                continue
            data = json.dumps(
                {"sequence": event.sequence, "event": event.event_type, "payload": event.payload},
                ensure_ascii=False,
                default=str,
            )
            yield f"id: {event.sequence}\nevent: {event.event_type}\ndata: {data}\n\n"

    return StreamingResponse(generator(), media_type="text/event-stream")


@router.post("/{workflow_id}/cancel")
async def cancel_workflow(
    workflow_id: str,
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[dict[str, str]]:
    run = await WorkflowService(session).request_cancel(tenant_id, workflow_id)
    await session.commit()
    return ApiResponse.ok({"workflow_id": workflow_id, "status": run.status})


@router.post("/{workflow_id}/resume")
async def resume_workflow(
    workflow_id: str,
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[dict[str, str]]:
    engine = _engine(session)
    async for _ in engine.resume(tenant_id=tenant_id, workflow_id=workflow_id):
        pass
    await session.commit()
    return ApiResponse.ok({"workflow_id": workflow_id, "status": "resumed"})
