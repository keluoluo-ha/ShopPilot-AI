"""Volcengine Ark text-to-video. Only status reads are safe to retry."""

import asyncio
import json
import re
from typing import Any

import httpx

from backend.core.config import Settings
from backend.core.errors import ExternalServiceError, NotConfiguredError
from backend.integrations.video import VideoProvider, VideoRenderRequest, VideoRenderResult


class SeedanceVideoProvider(VideoProvider):
    name = "seedance"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self.model = settings.seedance_model.strip()
        normalized = self.model.lower()
        # Ark provisioned IDs look like ``doubao-seedance-2-6-261215``; also accept
        # the bare family name (``doubao-seedance-2-6`` / ``Doubao-Seedance-2.6``)
        # so a hand-typed family name still gets the 30s ceiling.
        self.max_duration = (
            30
            if re.match(r"doubao-seedance-2[-.](?:5|6)(?:-|$)", normalized)
            else 15
        )
        base = settings.seedance_base_url.strip().rstrip("/")
        # Never send the Ark bearer token to an arbitrary host or redirect.
        if (
            base != "https://ark.cn-beijing.volces.com/api/v3"
            or settings.seedance_create_path != "/contents/generations/tasks"
            or settings.seedance_query_path != "/contents/generations/tasks/{id}"
            or not self.model
            or not settings.seedance_api_key.strip()
        ):
            raise NotConfiguredError("请核对 Seedance 模型、密钥和方舟北京区 API 地址。")
        self._create_url = base + settings.seedance_create_path
        self._query_url = base + settings.seedance_query_path

    @staticmethod
    def _decode(response: httpx.Response) -> dict[str, Any]:
        if not response.is_success:
            raise ExternalServiceError(f"Seedance 请求失败（HTTP {response.status_code}）")
        try:
            data = response.json()
        except ValueError:
            raise ExternalServiceError("Seedance 返回了无效 JSON") from None
        if not isinstance(data, dict):
            raise ExternalServiceError("Seedance 响应格式异常")
        return data

    async def render(self, request: VideoRenderRequest) -> VideoRenderResult:
        if not 5 <= request.duration_seconds <= self.max_duration:
            raise ExternalServiceError(f"当前模型支持 5–{self.max_duration} 秒的单段视频")
        prompt = request.script.strip()
        if request.storyboard:
            prompt += "\n分镜要求\n" + json.dumps(request.storyboard, ensure_ascii=False)
        headers = {"Authorization": f"Bearer {self._settings.seedance_api_key.strip()}"}
        async with httpx.AsyncClient(headers=headers, timeout=30) as client:
            try:
                response = await client.post(
                    self._create_url,
                    json={
                        "model": self.model,
                        "content": [{"type": "text", "text": prompt}],
                        "duration": request.duration_seconds,
                        "ratio": "9:16",
                    },
                )
            except httpx.RequestError:
                raise ExternalServiceError(
                    "创建结果未知，请先到方舟控制台核实，避免重复计费"
                ) from None
            task_id = self._decode(response).get("id")
            if not isinstance(task_id, str) or not re.fullmatch(r"[\w-]+", task_id):
                raise ExternalServiceError("Seedance 未返回有效任务编号，请核对控制台")
            if request.on_submitted:
                await request.on_submitted(task_id)
            try:
                async with asyncio.timeout(self._settings.seedance_timeout_seconds):
                    return await self._poll(client, task_id)
            except TimeoutError:
                raise ExternalServiceError(
                    "等待超时，方舟任务可能仍在运行，请按任务编号查询"
                ) from None

    async def _poll(self, client: httpx.AsyncClient, task_id: str) -> VideoRenderResult:
        url = self._query_url.format(id=task_id)
        while True:
            try:
                response = await client.get(url)
            except httpx.RequestError:
                await asyncio.sleep(self._settings.seedance_poll_seconds)
                continue
            if response.status_code == 429 or response.status_code >= 500:
                await asyncio.sleep(self._settings.seedance_poll_seconds)
                continue
            data = self._decode(response)
            if data.get("id", task_id) != task_id:
                raise ExternalServiceError("Seedance 返回的任务编号不匹配")
            status = data.get("status")
            if status in ("queued", "running"):
                await asyncio.sleep(self._settings.seedance_poll_seconds)
                continue
            if status == "cancelled":
                return VideoRenderResult(self.name, "cancelled", None, "方舟任务已取消")
            if status in ("failed", "expired"):
                error = data.get("error")
                code = error.get("code") if isinstance(error, dict) else None
                suffix = (
                    f" ({code})"
                    if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", code)
                    else ""
                )
                reason = "方舟任务已过期" if status == "expired" else "方舟视频生成失败"
                return VideoRenderResult(self.name, "failed", None, reason + suffix)
            if status != "succeeded":
                raise ExternalServiceError("Seedance 返回了未知任务状态")
            content = data.get("content")
            video = content.get("video_url") if isinstance(content, dict) else None
            if (
                not isinstance(video, str)
                or not video.startswith("https://")
                or not httpx.URL(video).host
            ):
                raise ExternalServiceError("Seedance 未返回有效视频链接")
            return VideoRenderResult(
                self.name, "completed", video, "视频已生成，请在 24 小时内下载"
            )
