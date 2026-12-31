"""Tests for full-flow structured workflow logging."""

from __future__ import annotations

import json
import logging
import sys
from typing import Any

import pytest
import structlog
import structlog._config as sc

from backend.core.logging import configure_logging

from backend.orchestration.engine import WorkflowEngine
from backend.orchestration.supervisor import GraphRuntime, build_supervisor_graph
from backend.orchestration.state import new_state
from backend.services.model_router.providers.base import ChatResult, Message, Usage
from backend.services.model_router.router import ModelRouter
from backend.tools.gateway import ToolGateway
from backend.tools.registry import ToolRegistry
from tests.workflow.test_supervisor_graph import INTENT, PLAN, _runner_factory


class ScriptedRouter(ModelRouter):
    def __init__(self, replies: list[dict[str, Any]]) -> None:
        self._replies = list(replies)

    async def chat(self, alias: str, messages: list[Message], **_kwargs: Any) -> ChatResult:  # type: ignore[override]
        reply = self._replies.pop(0) if self._replies else {"summary": "done"}
        return ChatResult(
            content=json.dumps(reply),
            usage=Usage(prompt_tokens=1, completion_tokens=1, total_tokens=2),
            provider="fake",
            model="fake",
        )

    async def aclose(self) -> None:  # pragma: no cover
        return None


@pytest.fixture
def capture_structlog(monkeypatch: pytest.MonkeyPatch):
    # Patch the stdlib logger that structlog's native wrapper delegates to.
    # This captures the exact rendered output without mutating structlog's
    # global configuration (which other test modules rely on).
    captured: list[str] = []

    class CaptureHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured.append(record.getMessage())

    root = logging.getLogger()
    handler = CaptureHandler(level=logging.INFO)
    root.addHandler(handler)
    old_level = root.level
    root.setLevel(logging.INFO)
    original_configure_logging = configure_logging

    def isolated_configure_logging() -> None:
        original_configure_logging()
        structlog.configure(
            processors=[
                structlog.contextvars.merge_contextvars,
                structlog.processors.add_log_level,
                structlog.processors.TimeStamper(fmt="iso", utc=True),
                structlog.processors.JSONRenderer(),
            ],
            wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
            logger_factory=structlog.stdlib.LoggerFactory(),
            cache_logger_on_first_use=False,
        )
    def _reset_cached_proxies() -> None:
        for mod in list(sys.modules.values()):
            for value in vars(mod).values():
                if isinstance(value, sc.BoundLoggerLazyProxy):
                    value.__dict__.pop("bind", None)
                    value._logger = None
                    value._processors = None

    monkeypatch.setattr("backend.core.logging.configure_logging", isolated_configure_logging)
    monkeypatch.setattr("apps.api.main.configure_logging", isolated_configure_logging)
    isolated_configure_logging()
    _reset_cached_proxies()
    structlog.contextvars.clear_contextvars()

    def read() -> list[dict[str, Any]]:
        return [
            json.loads(line)
            for chunk in captured
            for line in chunk.splitlines()
            if line.startswith("{") and '"event"' in line
        ]

    yield read
    _reset_cached_proxies()
    root.removeHandler(handler)
    root.setLevel(old_level)
    structlog.contextvars.clear_contextvars()


@pytest.mark.asyncio
async def test_supervisor_emits_full_flow_logs(capture_structlog) -> None:
    events: list[tuple[str, dict[str, Any]]] = []

    async def sink(event: str, data: dict[str, Any]) -> None:
        events.append((event, data))

    runtime = GraphRuntime(
        router=ScriptedRouter([INTENT, PLAN]),
        gateway=ToolGateway(ToolRegistry()),
        session=Any,  # type: ignore[arg-type]
        runner_factory=_runner_factory(),
        event_sink=sink,
        judge_enabled=False,
    )
    graph = build_supervisor_graph(runtime).compile()
    initial = new_state(
        workflow_id="wf_log_test", tenant_id=1, shop_id=2, user_query="how are sales?", currency="THB"
    )
    async for _ in graph.astream(initial, stream_mode="updates"):
        pass

    events_by_name = {name: data for name, data in events}
    assert "intent_parsed" in events_by_name
    assert "plan_created" in events_by_name
    assert "task_started" in events_by_name
    assert "task_finished" in events_by_name
    assert "evaluated" in events_by_name
    assert "report_ready" in events_by_name

    flow = {m["event"]: m for m in capture_structlog() if m.get("event", "").startswith("flow_")}
    assert "flow_intent" in flow
    assert "flow_plan" in flow
    assert "flow_plan_validated" in flow
    assert "flow_task_started" in flow
    assert "flow_agent_running" in flow
    assert "flow_agent_finished" in flow
    assert "flow_evaluated" in flow
    assert "flow_report_ready" in flow
    assert flow["flow_report_ready"]["workflow_id"] == "wf_log_test"
    assert flow["flow_plan"]["skills"] == []


@pytest.mark.asyncio
async def test_engine_binds_workflow_context_and_logs_lifecycle(
    capture_structlog, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[str] = []

    class FakeWorkflows:
        async def create_run(self, **_kwargs: Any) -> None:
            return None

        async def append_event(self, _tenant: int, _wf: str, event: str, _data: dict[str, Any]) -> None:
            events.append(event)

        async def finish_run(self, _tenant: int, _wf: str, **_kwargs: Any) -> None:
            return None

    class FakeGraph:
        def __init__(self, runtime: GraphRuntime) -> None:
            self._runtime = runtime

        def compile(self, **_kwargs: Any) -> "FakeGraph":
            return self

        async def astream(self, _initial: Any, config: Any, stream_mode: str) -> Any:
            ctx = structlog.contextvars.get_contextvars()
            assert ctx["workflow_id"] == config["configurable"]["thread_id"]
            sink = self._runtime.event_sink
            assert sink is not None
            await sink("intent_parsed", {"task_type": "general_analysis"})
            yield {
                "synthesize": {
                    "final_report": {"status": "completed", "sections": []},
                    "agent_results": {},
                }
            }

    class FakeSession:
        async def flush(self) -> None:
            return None

        async def commit(self) -> None:
            return None

        def add(self, _record: Any) -> None:
            return None

    monkeypatch.setattr("backend.orchestration.engine.build_supervisor_graph", lambda rt: FakeGraph(rt))
    engine = WorkflowEngine(
        session=FakeSession(),  # type: ignore[arg-type]
        router=object(),  # type: ignore[arg-type]
        gateway=ToolGateway(ToolRegistry()),
    )
    engine._workflows = FakeWorkflows()  # type: ignore[assignment]

    result = await engine.run(tenant_id=1, shop_id=2, user_query="test query")

    assert result["status"] == "completed"
    assert "intent_parsed" in events
    flow = {m["event"]: m for m in capture_structlog() if m.get("event", "").startswith("flow_")}
    assert flow["flow_event"]["event_name"] == "intent_parsed"
    assert flow["flow_started"]["query"] == "test query"
    assert flow["flow_completed"]["status"] == "completed"
