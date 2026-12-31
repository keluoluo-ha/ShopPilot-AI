"""Video job state machine backed by Redis.

The job record, timeline and render result are persisted with TTL so the
/content page can survive navigation and the progress stream can replay.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx
import structlog

from backend.core.errors import ExternalServiceError, ValidationError
from backend.core.redis import get_redis
from backend.integrations.video import VideoProvider, VideoRenderRequest, VideoRenderResult
from backend.integrations.video.download import save_video_to_workplace
from backend.integrations.video.factory import get_video_provider

logger = structlog.get_logger(__name__)

JOB_TTL_SECONDS = 24 * 60 * 60
_running: set[asyncio.Task[None]] = set()


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _key(tenant_id: int, job_id: str, suffix: str) -> str:
    return f"selleros:content:{tenant_id}:{job_id}:{suffix}"


class ContentJobService:
    def __init__(self, provider: VideoProvider | None = None) -> None:
        self._provider = provider or get_video_provider()

    def capabilities(self) -> dict[str, Any]:
        return {
            "provider": self._provider.name,
            "max_duration": getattr(self._provider, "max_duration", 180),
        }

    async def create_job(
        self,
        *,
        tenant_id: int,
        script: str,
        storyboard: list[dict[str, Any]],
        duration_seconds: int,
        product_id: int | None,
        market: str,
        currency: str,
    ) -> dict[str, Any]:
        limit = self.capabilities()["max_duration"]
        if not script.strip() or not 5 <= duration_seconds <= limit:
            raise ValidationError(f"脚本不能为空，视频时长须为 5–{limit} 秒")
        job_id = f"vid_{uuid.uuid4().hex[:12]}"
        job = {
            "job_id": job_id,
            "tenant_id": tenant_id,
            "status": "queued",
            "provider": self._provider.name,
            "script": script,
            "storyboard": storyboard,
            "duration_seconds": duration_seconds,
            "product_id": product_id,
            "market": market,
            "currency": currency,
            "created_at": _now(),
            "updated_at": _now(),
            "artifact_url": None,
            "detail": "",
            "timeline": [{"status": "queued", "at": _now(), "message": "任务已排队"}],
        }
        redis = get_redis()
        await redis.set(
            _key(tenant_id, job_id, "job"),
            json.dumps(job, ensure_ascii=False),
            ex=JOB_TTL_SECONDS,
        )
        task = asyncio.create_task(self._run(tenant_id, job_id))
        _running.add(task)
        task.add_done_callback(_running.discard)
        return job

    async def get_job(self, *, tenant_id: int, job_id: str) -> dict[str, Any] | None:
        raw = await get_redis().get(_key(tenant_id, job_id, "job"))
        return json.loads(raw) if raw else None

    async def list_jobs(self, *, tenant_id: int) -> list[dict[str, Any]]:
        redis = get_redis()
        keys = [key async for key in redis.scan_iter(match=f"selleros:content:{tenant_id}:*:job")]
        jobs: list[dict[str, Any]] = []
        for key in keys:
            raw = await redis.get(key)
            if raw:
                jobs.append(json.loads(raw))
        return sorted(jobs, key=lambda j: j.get("created_at", ""), reverse=True)

    async def events(self, *, tenant_id: int, job_id: str) -> list[dict[str, Any]]:
        job = await self.get_job(tenant_id=tenant_id, job_id=job_id)
        if not job:
            return []
        # A single Redis snapshot makes the terminal status and its event atomic.
        return [
            {**item, "sequence": seq, "event_type": item["status"]}
            for seq, item in enumerate(job["timeline"], start=1)
        ]

    async def stream(
        self, *, tenant_id: int, job_id: str
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        seen = 0
        last_sent = asyncio.get_running_loop().time()
        while True:
            events = await self.events(tenant_id=tenant_id, job_id=job_id)
            if not events:
                return
            for event in events[seen:]:
                seen += 1
                last_sent = asyncio.get_running_loop().time()
                yield event["event_type"], event
            if events[-1]["status"] in {"completed", "failed", "cancelled"}:
                return
            now = asyncio.get_running_loop().time()
            if now - last_sent >= 15:
                yield "keepalive", {}
                last_sent = now
            await asyncio.sleep(0.5)

    async def _run(self, tenant_id: int, job_id: str) -> None:
        async def submitted(task_id: str) -> None:
            await self._transition(
                tenant_id, job_id, "rendering", "方舟已接收任务", provider_task_id=task_id
            )

        try:
            await self._transition(tenant_id, job_id, "rendering", "开始渲染")
            job = await self.get_job(tenant_id=tenant_id, job_id=job_id)
            if job is None:
                return
            result = await self._provider.render(
                VideoRenderRequest(
                    job_id=job_id,
                    on_submitted=submitted,
                    script=job["script"],
                    storyboard=job["storyboard"],
                    duration_seconds=int(job["duration_seconds"]),
                    product_id=job.get("product_id"),
                    market=job.get("market", ""),
                    currency=job.get("currency", ""),
                )
            )
            if result.artifact_url and result.artifact_url.startswith("https://"):
                try:
                    path = await save_video_to_workplace(result.artifact_url, job_id)
                    result = VideoRenderResult(
                        result.provider,
                        result.status,
                        str(path),
                        f"{result.detail} · 已保存到本地 {path}",
                    )
                except (ValueError, httpx.HTTPError, OSError) as exc:
                    logger.warning("content_job_download_failed", job_id=job_id, error=str(exc))
                    result = VideoRenderResult(
                        result.provider,
                        result.status,
                        result.artifact_url,
                        f"{result.detail} · 本地保存失败，请使用临时链接下载",
                    )
            await self._transition(
                tenant_id,
                job_id,
                result.status,
                result.detail,
                artifact_url=result.artifact_url,
                provider=result.provider,
            )
        except ExternalServiceError as exc:
            await self._transition(tenant_id, job_id, "failed", exc.message)
        except Exception as exc:  # noqa: BLE001
            logger.error("content_job_failed", job_id=job_id, error=type(exc).__name__, detail=str(exc))
            await self._transition(tenant_id, job_id, "failed", "视频任务异常，请检查服务日志")

    async def _transition(
        self,
        tenant_id: int,
        job_id: str,
        status: str,
        message: str,
        *,
        artifact_url: str | None = None,
        provider: str | None = None,
        provider_task_id: str | None = None,
    ) -> None:
        redis = get_redis()
        raw = await redis.get(_key(tenant_id, job_id, "job"))
        if not raw:
            return
        job = json.loads(raw)
        job["status"] = status
        job["updated_at"] = _now()
        job["detail"] = message
        if provider_task_id:
            job["provider_task_id"] = provider_task_id
        if artifact_url is not None:
            job["artifact_url"] = artifact_url
        if provider is not None:
            job["provider"] = provider
        job["timeline"].append({"status": status, "message": message, "at": job["updated_at"]})
        await redis.set(
            _key(tenant_id, job_id, "job"),
            json.dumps(job, ensure_ascii=False),
            ex=JOB_TTL_SECONDS,
        )


def get_content_job_service() -> ContentJobService:
    return ContentJobService()
