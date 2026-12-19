"""Phase 3A: routing and mock creative-tool contracts."""

from __future__ import annotations

from typing import Any

import pytest

from backend.orchestration.state import AgentName
from backend.orchestration.supervisor import _heuristic_plan
from backend.tools.catalog import build_default_registry
from backend.tools.gateway import ToolGateway
from backend.tools.registry import ToolContext


def _context(agent: AgentName) -> ToolContext:
    return ToolContext(
        session=None,  # type: ignore[arg-type] - creative mock tools do not use the session
        tenant_id=1,
        shop_id=1,
        workflow_id="wf_phase3a",
        task_key="creative_task",
        agent=agent,
        currency="THB",
    )


def test_heuristic_plan_routes_growth_package() -> None:
    plan = _heuristic_plan("给商品 1 生成视频脚本、达人角度和广告素材")
    routes = {(task.task_key, task.agent) for task in plan.tasks}
    assert ("content_script", AgentName.CONTENT) in routes
    assert ("influencer_angles", AgentName.INFLUENCER) in routes
    assert ("ad_creative", AgentName.ADS) in routes


@pytest.mark.asyncio
async def test_mock_creative_tools_are_permissioned_and_executable() -> None:
    registry = build_default_registry()
    gateway = ToolGateway(registry)

    script = await gateway.call(
        "generate_script",
        {"product_id": 1, "duration_seconds": 30, "focus": "夏季使用"},
        _context(AgentName.CONTENT),
    )
    assert script.ok
    assert "3s hook" in script.data["script"]
    assert script.data["cta"]

    storyboard = await gateway.call(
        "generate_storyboard", {"duration_seconds": 30}, _context(AgentName.CONTENT)
    )
    assert storyboard.ok
    assert len(storyboard.data["scenes"]) >= 4

    influencer = await gateway.call(
        "suggest_influencer_angle", {"category": "beauty"}, _context(AgentName.INFLUENCER)
    )
    assert influencer.ok
    assert influencer.data["suggestions"][0]["priority"] == "high"

    ads = await gateway.call(
        "generate_ad_creative",
        {"product_id": 1, "focus": "高性价比"},
        _context(AgentName.ADS),
    )
    assert ads.ok
    assert ads.data["titles"]
    assert ads.data["risks"]


@pytest.mark.asyncio
async def test_creative_tools_are_denied_for_wrong_agent() -> None:
    gateway = ToolGateway(build_default_registry())
    result: Any = await gateway.call(
        "generate_script",
        {"product_id": 1, "duration_seconds": 30},
        _context(AgentName.ANALYTICS),
    )
    assert not result.ok
    assert result.record is not None and result.record.status == "denied"
