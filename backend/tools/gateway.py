"""Tool Gateway: the only path from an agent to a tool.

Enforces, in order:
1. the tool exists
2. the calling agent is allowed to use it (registry permission policy)
3. the risk level is acceptable (L0/L1 execute; L2/L3 raise for approval)
4. arguments validate against the tool's JSON schema
5. the call runs under a timeout and every outcome is audited

The LLM never executes anything directly; it can only name a tool and
arguments, and the gateway decides.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

import structlog
from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from backend.orchestration.state import RiskLevel
from backend.tools.registry import (
    ToolContext,
    ToolPermissionError,
    ToolRegistry,
    ToolRiskError,
)

logger = structlog.get_logger(__name__)

EXECUTABLE_RISK = {RiskLevel.L0, RiskLevel.L1}


@dataclass
class ToolCallRecord:
    tool_name: str
    agent: str
    task_key: str
    arguments: dict[str, Any]
    status: str = "pending"  # ok | denied | needs_approval | error | timeout
    latency_ms: int = 0
    error: str | None = None
    result_preview: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "tool_name": self.tool_name,
            "agent": self.agent,
            "task_key": self.task_key,
            "arguments": self.arguments,
            "status": self.status,
            "latency_ms": self.latency_ms,
            "error": self.error,
            "result_preview": self.result_preview,
        }


@dataclass
class ToolResult:
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    record: ToolCallRecord | None = None


class ToolGateway:
    def __init__(
        self,
        registry: ToolRegistry,
        *,
        audit_sink: list[ToolCallRecord] | None = None,
        allow_risk: set[RiskLevel] | None = None,
    ) -> None:
        self._registry = registry
        self._audit = audit_sink if audit_sink is not None else []
        self._allow_risk = allow_risk or EXECUTABLE_RISK

    @property
    def audit_log(self) -> list[ToolCallRecord]:
        return self._audit

    def _validate_arguments(self, schema: dict[str, Any], arguments: dict[str, Any]) -> str | None:
        if not schema:
            return None
        validator = Draft202012Validator(schema)
        errors = sorted(validator.iter_errors(arguments), key=lambda e: list(e.path))
        if not errors:
            return None
        first = errors[0]
        location = ".".join(str(part) for part in first.path) or "(root)"
        return f"Invalid arguments at {location}: {first.message}"

    async def call(
        self, tool_name: str, arguments: dict[str, Any], context: ToolContext
    ) -> ToolResult:
        record = ToolCallRecord(
            tool_name=tool_name,
            agent=context.agent.value,
            task_key=context.task_key,
            arguments=arguments,
        )
        started = time.perf_counter()

        def finish(
            status: str, *, error: str | None = None, data: dict[str, Any] | None = None
        ) -> ToolResult:
            record.status = status
            record.error = error
            record.latency_ms = int((time.perf_counter() - started) * 1000)
            record.result_preview = {
                key: value for key, value in (data or {}).items() if len(str(value)) < 500
            }
            self._audit.append(record)
            logger.info(
                "flow_tool_call",
                workflow_id=context.workflow_id,
                task=context.task_key,
                agent=context.agent.value,
                tool=tool_name,
                arguments=arguments,
                status=status,
                latency_ms=record.latency_ms,
                error=error,
                result_preview=record.result_preview,
            )
            return ToolResult(ok=status == "ok", data=data or {}, error=error, record=record)

        try:
            tool = self._registry.get(tool_name)
        except KeyError as exc:
            return finish("error", error=str(exc))

        if context.agent not in tool.spec.agents:
            return finish(
                "denied",
                error=f"Agent '{context.agent}' is not allowed to use tool '{tool_name}'",
            )
        if tool.spec.risk not in self._allow_risk:
            return finish(
                "needs_approval",
                error=f"Tool '{tool_name}' has risk {tool.spec.risk} and requires approval",
            )

        schema_error = self._validate_arguments(tool.spec.parameters, arguments)
        if schema_error:
            return finish("error", error=schema_error)

        try:
            data = await asyncio.wait_for(
                tool.handler(context, arguments), timeout=tool.spec.timeout_seconds
            )
        except TimeoutError:
            return finish("timeout", error=f"Tool '{tool_name}' timed out")
        except (ToolPermissionError, ToolRiskError) as exc:
            return finish("denied", error=str(exc))
        except Exception as exc:  # noqa: BLE001 - recorded, never crashes the workflow
            logger.warning("tool_failed", tool=tool_name, error=str(exc))
            return finish("error", error=f"{type(exc).__name__}: {exc}")

        return finish("ok", data=data)
