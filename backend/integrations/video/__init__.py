"""Video provider boundary for offline and remote rendering."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class VideoRenderRequest:
    job_id: str
    script: str
    storyboard: list[dict[str, Any]]
    duration_seconds: int
    product_id: int | None
    market: str
    currency: str
    on_submitted: Callable[[str], Awaitable[None]] | None = None


@dataclass(frozen=True)
class VideoRenderResult:
    provider: str
    status: str
    artifact_url: str | None
    detail: str


class VideoProvider(ABC):
    name: str
    max_duration: int = 180

    @abstractmethod
    async def render(self, request: VideoRenderRequest) -> VideoRenderResult:
        """Start or perform a render. Implementations must not invent data."""


class MockVideoProvider(VideoProvider):
    """Deterministic offline provider: no network calls, no real video file."""

    name = "mock"

    async def render(self, request: VideoRenderRequest) -> VideoRenderResult:
        return VideoRenderResult(
            provider=self.name,
            status="completed",
            artifact_url=f"mock://video/{request.job_id}",
            detail=(
                f"Mock render of {request.duration_seconds}s video from "
                f"{len(request.storyboard)} storyboard scenes."
            ),
        )
