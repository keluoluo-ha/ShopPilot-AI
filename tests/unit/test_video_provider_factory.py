"""Phase 3C contract tests, never use a developer's credentials or network."""

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import respx

from apps.api.main import create_app
from backend.core.config import Settings
from backend.core.errors import ExternalServiceError, NotConfiguredError
from backend.integrations.video import MockVideoProvider, VideoRenderRequest
from backend.integrations.video.download import save_video_to_workplace
from backend.integrations.video.factory import get_video_provider, reset_video_provider
from backend.orchestration.supervisor import _heuristic_plan

URL = "https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks"
VIDEO = "https://example.org/render.mp4"
REQUEST = VideoRenderRequest("vid_test", "商品展示", [{"scene": 1}], 10, 1, "TH", "THB")


@pytest.fixture(autouse=True)
def settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Settings]:
    config = Settings(
        video_provider="seedance",
        seedance_api_key="test-key",
        seedance_model="doubao-seedance-2-0-test",
        seedance_base_url="https://ark.cn-beijing.volces.com/api/v3",
        seedance_create_path="/contents/generations/tasks",
        seedance_query_path="/contents/generations/tasks/{id}",
        seedance_timeout_seconds=10,
    )
    config.seedance_poll_seconds = 0.001
    config.video_dir = Path(tmp_path)
    monkeypatch.setattr("backend.integrations.video.factory.get_settings", lambda: config)
    monkeypatch.setattr("backend.integrations.video.download.get_settings", lambda: config)
    monkeypatch.setattr(
        "backend.services.content.jobs.save_video_to_workplace",
        lambda url, job_id: save_video_to_workplace(url, job_id),
    )
    reset_video_provider()
    yield config
    reset_video_provider()


@pytest.mark.parametrize(
    "field",
    [
        "video_provider",
        "seedance_api_key",
        "seedance_model",
        "seedance_base_url",
        "seedance_create_path",
        "seedance_query_path",
    ],
)
def test_missing_config(settings: Settings, field: str) -> None:
    setattr(settings, field, " ")
    assert isinstance(get_video_provider(), MockVideoProvider)


def test_default_mock(settings: Settings) -> None:
    settings.video_provider = Settings.model_fields["video_provider"].default
    assert isinstance(get_video_provider(), MockVideoProvider)


def test_seedance_20_mini_max_duration(settings: Settings) -> None:
    settings.seedance_model = "doubao-seedance-2-0-mini-260615"
    reset_video_provider()
    provider = get_video_provider()
    assert provider.name == "seedance"
    assert provider.max_duration == 15  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "model",
    ["doubao-seedance-2-6-261215", "doubao-seedance-2-6", "Doubao-Seedance-2.6"],
)
def test_seedance_26_max_duration(settings: Settings, model: str) -> None:
    settings.seedance_model = model
    reset_video_provider()
    provider = get_video_provider()
    assert provider.name == "seedance"
    assert provider.max_duration == 30  # type: ignore[attr-defined]


def test_untrusted_destination(settings: Settings) -> None:
    settings.seedance_base_url = "https://example.org"
    with pytest.raises(NotConfiguredError):
        get_video_provider()


@respx.mock
async def test_render() -> None:
    create = respx.post(URL).respond(200, json={"id": "cgt-1"})
    status = respx.get(URL + "/cgt-1").mock(
        side_effect=[
            httpx.Response(429),
            httpx.Response(200, json={"status": "queued"}),
            httpx.Response(200, json={"status": "running"}),
            httpx.Response(200, json={"status": "succeeded", "content": {"video_url": VIDEO}}),
        ]
    )
    result = await get_video_provider().render(REQUEST)
    assert create.call_count == 1 and status.call_count == 4
    req = create.calls[0].request
    assert req.headers["authorization"] == "Bearer test-key"
    data = json.loads(req.content)
    assert data["duration"] == 10 and data["ratio"] == "9:16"
    assert data["model"] == "doubao-seedance-2-0-test"
    assert "商品展示" in data["content"][0]["text"] and "scene" in data["content"][0]["text"]
    assert result.artifact_url == VIDEO and result.status == "completed"


@pytest.mark.parametrize(
    "payload",
    [
        {"status": "succeeded"},
        {"status": "succeeded", "content": {"video_url": "javascript:bad"}},
        {"status": "unknown"},
        {"id": "wrong", "status": "running"},
    ],
)
@respx.mock
async def test_invalid_response(payload: dict) -> None:
    respx.post(URL).respond(200, json={"id": "cgt-1"})
    respx.get(URL + "/cgt-1").respond(200, json=payload)
    with pytest.raises(ExternalServiceError):
        await get_video_provider().render(REQUEST)


@respx.mock
async def test_timeout(settings: Settings) -> None:
    settings.seedance_timeout_seconds = 0.01
    create = respx.post(URL).respond(200, json={"id": "cgt-1"})
    respx.get(URL + "/cgt-1").respond(200, json={"status": "running"})
    with pytest.raises(ExternalServiceError, match="超时"):
        await get_video_provider().render(REQUEST)
    assert create.call_count == 1


@respx.mock
async def test_no_create_retry() -> None:
    create = respx.post(URL).mock(side_effect=httpx.ReadTimeout("secret"))
    with pytest.raises(ExternalServiceError, match="重复计费"):
        await get_video_provider().render(REQUEST)
    assert create.call_count == 1


@pytest.mark.parametrize(
    ("remote", "terminal"),
    [
        ("succeeded", "completed"),
        ("cancelled", "cancelled"),
        ("expired", "failed"),
        ("failed", "failed"),
    ],
)
@respx.mock
async def test_job_api(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, remote: str, terminal: str) -> None:
    class Store:
        data: dict[str, str] = {}

        async def get(self, key: str) -> str | None:
            return self.data.get(key)

        async def set(self, key: str, value: str, ex: int) -> None:
            self.data[key] = value

    monkeypatch.setattr("backend.services.content.jobs.get_redis", Store)
    ready = asyncio.Event()
    finish = asyncio.Event()

    async def poll(request: httpx.Request) -> httpx.Response:
        ready.set()
        await finish.wait()
        return httpx.Response(200, json={"status": remote, "content": {"video_url": VIDEO}})

    create = respx.post(URL).respond(200, json={"id": "cgt-1"})
    respx.get(URL + "/cgt-1").mock(side_effect=poll)
    download = respx.get(VIDEO).respond(200, content=b"fake-mp4")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()),
        base_url="http://test/api/v1/content/",
        headers={"X-Tenant-ID": "1"},
    ) as c:
        info = (await c.get("provider")).json()["data"]
        assert info == {"provider": "seedance", "max_duration": 15}
        assert (
            await c.post("jobs", json={"script": "demo", "duration_seconds": 30})
        ).status_code == 422
        assert (
            await c.post("jobs", json={"script": "demo", "expected_provider": "mock"})
        ).status_code == 422
        job = (await c.post("jobs", json={"script": "demo"})).json()["data"]
        assert job["duration_seconds"] == 15
        path = "jobs/" + job["job_id"]
        await asyncio.wait_for(ready.wait(), 2)
        running = (await c.get(path)).json()["data"]
        assert running["status"] == "rendering" and running["provider_task_id"] == "cgt-1"
        assert (await c.get(path, headers={"X-Tenant-ID": "2"})).status_code == 404
        finish.set()
        events = await asyncio.wait_for(c.get(path + "/events"), 3)
        names = [line[7:] for line in events.text.splitlines() if line.startswith("event: ")]
        assert names == ["queued", "rendering", "rendering", terminal, "stream_end"]
        final = (await c.get(path)).json()["data"]
        assert final["status"] == terminal and create.call_count == 1
        if terminal == "completed":
            assert download.called
            assert final["artifact_url"].endswith(".mp4")
        else:
            assert final["artifact_url"] is None


@pytest.mark.parametrize(
    ("query", "role"),
    [
        ("给这个商品生成 30 秒带货视频脚本", "content"),
        ("拆解这个类目的爆款视频结构", "content"),
        ("推荐达人合作角度", "influencer"),
        ("生成广告素材方案", "ads"),
    ],
)
def test_workflow_fallback(query: str, role: str) -> None:
    assert role in {task.agent.value for task in _heuristic_plan(query).tasks}
