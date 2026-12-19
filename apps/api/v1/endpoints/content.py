"""Create, inspect and stream content jobs."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from apps.api.v1.endpoints.auth import get_tenant_id
from backend.core.errors import ValidationError
from backend.core.response import ApiResponse
from backend.services.content.jobs import get_content_job_service

router = APIRouter(prefix="/content", tags=["content"])


class CreateContentJobRequest(BaseModel):
    expected_provider: str | None = None
    script: str = Field(min_length=1, max_length=8000)
    storyboard: list[dict[str, Any]] = Field(default_factory=list)
    duration_seconds: int | None = Field(default=None, ge=5, le=180)
    product_id: int | None = Field(default=None, ge=1)
    market: str = "TH"
    currency: str = "THB"


@router.get("/provider")
async def provider_info(tenant_id: int = Depends(get_tenant_id)) -> ApiResponse[dict[str, Any]]:
    return ApiResponse.ok(get_content_job_service().capabilities())


@router.post("/jobs")
async def create_job(
    payload: CreateContentJobRequest,
    tenant_id: int = Depends(get_tenant_id),
) -> ApiResponse[dict[str, Any]]:
    service = get_content_job_service()
    if (
        payload.expected_provider
        and payload.expected_provider != service.capabilities()["provider"]
    ):
        raise ValidationError("视频服务已变更，请刷新页面后确认")
    job = await service.create_job(
        tenant_id=tenant_id,
        script=payload.script,
        storyboard=payload.storyboard,
        duration_seconds=payload.duration_seconds
        or min(30, service.capabilities()["max_duration"]),
        product_id=payload.product_id,
        market=payload.market,
        currency=payload.currency,
    )
    return ApiResponse.ok(job)


@router.get("/jobs")
async def list_jobs(tenant_id: int = Depends(get_tenant_id)) -> ApiResponse[list[dict[str, Any]]]:
    return ApiResponse.ok(await get_content_job_service().list_jobs(tenant_id=tenant_id))


@router.get("/jobs/{job_id}")
async def get_job(
    job_id: str,
    tenant_id: int = Depends(get_tenant_id),
) -> ApiResponse[dict[str, Any]]:
    from backend.core.errors import NotFoundError

    job = await get_content_job_service().get_job(tenant_id=tenant_id, job_id=job_id)
    if job is None:
        raise NotFoundError(f"Content job {job_id} not found")
    return ApiResponse.ok(job)


@router.get("/jobs/{job_id}/events")
async def stream_events(
    job_id: str,
    tenant_id: int = Depends(get_tenant_id),
) -> StreamingResponse:
    from backend.core.errors import NotFoundError

    service = get_content_job_service()
    if await service.get_job(tenant_id=tenant_id, job_id=job_id) is None:
        raise NotFoundError(f"Content job {job_id} not found")

    def encode(event_type: str, event: dict[str, Any]) -> str:
        return (
            f"id: {event.get('sequence', 0)}\n"
            f"event: {event_type}\n"
            f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"
        )

    async def generator() -> AsyncIterator[str]:
        async for event_type, event in service.stream(tenant_id=tenant_id, job_id=job_id):
            yield ": keepalive\n\n" if event_type == "keepalive" else encode(event_type, event)
        yield "event: stream_end\ndata: {}\n\n"

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
