"""Phase 3B: mock video job state machine tests."""

from __future__ import annotations

import asyncio

import pytest

from backend.integrations.video import VideoRenderRequest, VideoRenderResult
from backend.services.content.jobs import ContentJobService


class InstantProvider:
    name = "test-mock"

    async def render(self, request: VideoRenderRequest) -> VideoRenderResult:
        return VideoRenderResult(
            provider=self.name,
            status="completed",
            artifact_url=f"mock://video/{request.job_id}",
            detail="test render complete",
        )


@pytest.mark.asyncio
async def test_job_transitions_to_completed(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[str, str] = {}

    class FakeRedis:
        async def set(self, key: str, value: str, ex: int | None = None) -> None:
            store[key] = value

        async def get(self, key: str) -> str | None:
            return store.get(key)

        def scan_iter(self, match: str):  # type: ignore[no-untyped-def]
            return iter([])

    monkeypatch.setattr("backend.services.content.jobs.get_redis", lambda: FakeRedis())
    service = ContentJobService(InstantProvider())
    job = await service.create_job(
        tenant_id=1,
        script="hook / body / CTA",
        storyboard=[{"scene": 1}],
        duration_seconds=30,
        product_id=1,
        market="TH",
        currency="THB",
    )
    for _ in range(40):
        current = await service.get_job(tenant_id=1, job_id=job["job_id"])
        if current and current["status"] == "completed":
            break
        await asyncio.sleep(0.05)
    assert current is not None
    assert current["status"] == "completed"
    assert current["artifact_url"] == f"mock://video/{job['job_id']}"
    events = await service.events(tenant_id=1, job_id=job["job_id"])
    assert [e["event_type"] for e in events][-1] == "completed"
