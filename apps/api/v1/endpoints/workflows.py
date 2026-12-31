"""Workflow endpoints: start, stream (SSE), snapshot, trace, resume and cancel.

`POST /workflows` starts a run in the background and returns its id
immediately. `GET /workflows/{id}/events` streams the persisted event timeline
as Server-Sent Events, replaying history and then tailing new events until the
run finishes. `GET /workflows/{id}/snapshot` returns the current per-task
status for live UI rendering; `GET /workflows/{id}/trace` returns the full
timeline with agent runs, tool calls and evaluation history.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import structlog
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.v1.endpoints.auth import get_tenant_id
from backend.core.db import get_session, get_session_factory
from backend.core.response import ApiResponse
from backend.orchestration.engine import WorkflowEngine
from backend.services.model_router.factory import get_model_router
from backend.services.workflows.service import TERMINAL_STATUSES, WorkflowService
from backend.tools.catalog import get_tool_registry
from backend.tools.gateway import ToolGateway

router = APIRouter(prefix="/workflows", tags=["workflows"])
logger = structlog.get_logger(__name__)

SSE_POLL_SECONDS = 1.0
SSE_KEEPALIVE_SECONDS = 15.0
CONTEXT_MARK = "\n\n【上轮任务背景】"


class StartWorkflowRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    shop_id: int = Field(ge=1)
    market: str = "TH"
    currency: str = "THB"
    conversation_id: str | None = None


def _engine(session: AsyncSession) -> WorkflowEngine:
    return WorkflowEngine(
        session=session,
        router=get_model_router(),
        gateway=ToolGateway(get_tool_registry()),
    )


async def _run_in_background(
    *,
    tenant_id: int,
    workflow_id: str,
    shop_id: int,
    query: str,
    market: str,
    currency: str,
) -> None:
    """Execute a workflow on its own session so the request can return early."""
    try:
        async with get_session_factory()() as session:
            await _engine(session).run_existing(
                tenant_id=tenant_id,
                workflow_id=workflow_id,
                shop_id=shop_id,
                user_query=query,
                market=market,
                currency=currency,
            )
            await session.commit()
    except Exception:  # noqa: BLE001 - the engine already persisted the failure
        logger.exception("background_workflow_failed", workflow_id=workflow_id)


@router.post("")
async def start_workflow(
    payload: StartWorkflowRequest,
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[dict[str, Any]]:
    engine = _engine(session)
    conversation_id = payload.conversation_id or f"conv_{uuid.uuid4().hex[:16]}"
    workflow_id = await engine.start(
        tenant_id=tenant_id,
        shop_id=payload.shop_id,
        user_query=payload.query,
        conversation_id=conversation_id,
    )
    await session.commit()
    asyncio.create_task(
        _run_in_background(
            tenant_id=tenant_id,
            workflow_id=workflow_id,
            shop_id=payload.shop_id,
            query=payload.query,
            market=payload.market,
            currency=payload.currency,
        )
    )
    logger.info(
        "flow_submitted",
        workflow_id=workflow_id,
        conversation_id=conversation_id,
        tenant_id=tenant_id,
        shop_id=payload.shop_id,
        query=payload.query,
    )
    return ApiResponse.ok(
        {"workflow_id": workflow_id, "conversation_id": conversation_id, "status": "running"}
    )


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: str,
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[dict[str, Any]]:
    runs = await WorkflowService(session).list_runs(
        tenant_id, limit=100, conversation_id=conversation_id
    )
    runs = [run for run in runs if run.conversation_id == conversation_id]
    runs.reverse()
    return ApiResponse.ok(
        {
            "conversation_id": conversation_id,
            "turns": [
                {
                    "workflow_id": run.workflow_id,
                    "query": run.user_query.split(CONTEXT_MARK)[0],
                    "status": run.status,
                    "final_report": run.final_report,
                    "started_at": run.started_at,
                }
                for run in runs
            ],
        }
    )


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
                "conversation_id": run.conversation_id,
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


@router.get("/{workflow_id}/snapshot")
async def get_snapshot(
    workflow_id: str,
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[dict[str, Any]]:
    service = WorkflowService(session)
    run = await service.get_run(tenant_id, workflow_id)
    events = await service.list_events(tenant_id, workflow_id)

    tasks: dict[str, dict[str, Any]] = {}
    for event in events:
        payload = event.payload or {}
        key = payload.get("task_key")
        if not key:
            continue
        task = tasks.setdefault(key, {"task_key": key, "status": "pending"})
        if event.event_type == "task_started":
            task.update(status="running", agent=payload.get("agent"))
        elif event.event_type == "task_finished":
            task.update(status=payload.get("status", "completed"), summary=payload.get("summary"))

    return ApiResponse.ok(
        {
            "workflow_id": workflow_id,
            "status": run.status,
            "replan_count": run.replan_count,
            "tasks": sorted(tasks.values(), key=lambda t: t["task_key"]),
            "final_report": run.final_report,
            "last_sequence": events[-1].sequence if events else 0,
        }
    )


@router.get("/{workflow_id}/events")
async def stream_events(
    workflow_id: str,
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
    after: int = Query(default=0, ge=0),
) -> StreamingResponse:
    service = WorkflowService(session)
    await service.get_run(tenant_id, workflow_id)  # 404 before streaming starts

    def encode(event: Any) -> str:
        data = json.dumps(
            {"sequence": event.sequence, "event": event.event_type, "payload": event.payload},
            ensure_ascii=False,
            default=str,
        )
        return f"id: {event.sequence}\nevent: {event.event_type}\ndata: {data}\n\n"

    async def generator() -> AsyncIterator[str]:
        # Replay what is already persisted, then tail new events until the run ends.
        cursor = after
        idle = 0.0
        while True:
            events = await service.list_events_after(tenant_id, workflow_id, cursor)
            for event in events:
                cursor = event.sequence
                yield encode(event)
            current = await service.get_run_status(tenant_id, workflow_id)
            if current in TERMINAL_STATUSES:
                # One final read so the last events are never missed.
                events = await service.list_events_after(tenant_id, workflow_id, cursor)
                for event in events:
                    cursor = event.sequence
                    yield encode(event)
                yield f"event: stream_end\ndata: {json.dumps({'status': current})}\n\n"
                return
            if events:
                idle = 0.0
            else:
                idle += SSE_POLL_SECONDS
                if idle >= SSE_KEEPALIVE_SECONDS:
                    idle = 0.0
                    yield ": keepalive\n\n"
            await asyncio.sleep(SSE_POLL_SECONDS)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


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
