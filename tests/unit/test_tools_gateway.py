"""Unit tests: tool registry permissions and gateway enforcement."""

from __future__ import annotations

from typing import Any

import pytest

from backend.orchestration.state import AgentName, RiskLevel
from backend.tools.gateway import ToolGateway
from backend.tools.registry import ToolContext, ToolRegistry, ToolSpec


def _context(agent: AgentName = AgentName.ANALYTICS) -> ToolContext:
    return ToolContext(
        session=Any,  # type: ignore[arg-type] - unused by these handlers
        tenant_id=1,
        shop_id=2,
        workflow_id="wf_test",
        task_key="t1",
        agent=agent,
    )


def _registry(handler) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(
        ToolSpec(
            name="echo",
            description="echoes value",
            parameters={
                "type": "object",
                "properties": {"value": {"type": "integer"}},
                "required": ["value"],
                "additionalProperties": False,
            },
            risk=RiskLevel.L0,
            agents={AgentName.ANALYTICS},
        ),
        handler,
    )
    registry.register(
        ToolSpec(
            name="dangerous",
            description="external write",
            parameters={"type": "object", "properties": {}},
            risk=RiskLevel.L2,
            agents={AgentName.ANALYTICS},
        ),
        handler,
    )
    return registry


async def _echo(_ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return {"echoed": args["value"]}


class TestGateway:
    @pytest.mark.asyncio
    async def test_allowed_call_executes_and_is_audited(self) -> None:
        gateway = ToolGateway(_registry(_echo))
        result = await gateway.call("echo", {"value": 7}, _context())
        assert result.ok
        assert result.data == {"echoed": 7}
        assert gateway.audit_log[0].status == "ok"

    @pytest.mark.asyncio
    async def test_wrong_agent_is_denied(self) -> None:
        gateway = ToolGateway(_registry(_echo))
        result = await gateway.call("echo", {"value": 7}, _context(AgentName.PRODUCT))
        assert not result.ok
        assert result.record is not None and result.record.status == "denied"

    @pytest.mark.asyncio
    async def test_invalid_arguments_rejected_by_schema(self) -> None:
        gateway = ToolGateway(_registry(_echo))
        result = await gateway.call("echo", {"value": "not-an-int"}, _context())
        assert not result.ok
        assert "Invalid arguments" in (result.error or "")

    @pytest.mark.asyncio
    async def test_missing_required_argument(self) -> None:
        gateway = ToolGateway(_registry(_echo))
        result = await gateway.call("echo", {}, _context())
        assert not result.ok

    @pytest.mark.asyncio
    async def test_high_risk_requires_approval(self) -> None:
        gateway = ToolGateway(_registry(_echo))
        result = await gateway.call("dangerous", {}, _context())
        assert not result.ok
        assert result.record is not None and result.record.status == "needs_approval"

    @pytest.mark.asyncio
    async def test_unknown_tool_recorded_as_error(self) -> None:
        gateway = ToolGateway(_registry(_echo))
        result = await gateway.call("nope", {}, _context())
        assert not result.ok
        assert result.record is not None and result.record.status == "error"

    @pytest.mark.asyncio
    async def test_handler_exception_is_captured(self) -> None:
        async def boom(_ctx: ToolContext, _args: dict[str, Any]) -> dict[str, Any]:
            raise RuntimeError("kaboom")

        gateway = ToolGateway(_registry(boom))
        result = await gateway.call("echo", {"value": 1}, _context())
        assert not result.ok
        assert "kaboom" in (result.error or "")

    def test_registry_filters_tools_per_agent(self) -> None:
        registry = _registry(_echo)
        assert {t.spec.name for t in registry.for_agent(AgentName.ANALYTICS)} == {
            "echo",
            "dangerous",
        }
        assert registry.for_agent(AgentName.RESEARCH) == []
