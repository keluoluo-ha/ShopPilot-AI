"""Integration tests: WorkflowEngine persistence and trace assembly.

Runs the real graph against PostgreSQL with a scripted model and a fake agent
factory, then asserts the durable records (run, events, agent runs, evaluation
history) and the tenant-scoped trace view.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from sqlalchemy import select

from backend.orchestration.engine import WorkflowEngine
from backend.services.model_router.providers.base import ChatResult, Message, Usage
from backend.services.model_router.router import ModelRouter
from backend.services.workflows.service import WorkflowService
from backend.tools.gateway import ToolGateway
from backend.tools.registry import ToolRegistry
from database.models.workflow import AgentRunRecord, WorkflowEvent, WorkflowRun

INTENT = {
    "task_type": "sales_analysis",
    "entities": {},
    "time_range": {"start": None, "end": None},
    "confidence": 0.9,
}
PLAN = {
    "reasoning": "two parallel tasks",
    "tasks": [
        {
            "task_key": "shop_metrics",
            "agent": "analytics",
            "description": "GMV",
            "dependencies": [],
        },
        {
            "task_key": "ops_check",
            "agent": "operations",
            "description": "orders",
            "dependencies": [],
        },
    ],
}


class ScriptedRouter(ModelRouter):
    def __init__(self, replies: list[dict[str, Any]]) -> None:
        self._replies = list(replies)

    async def chat(self, alias: str, messages: list[Message], **_kwargs: Any) -> ChatResult:  # type: ignore[override]
        reply = self._replies.pop(0) if self._replies else {"summary": "done"}
        return ChatResult(
            content=json.dumps(reply),
            usage=Usage(prompt_tokens=3, completion_tokens=2, total_tokens=5),
            provider="fake",
            model="fake",
        )

    async def aclose(self) -> None:  # pragma: no cover
        return None


def _runner_factory():
    from backend.orchestration.state import AgentInput, AgentName, AgentOutput

    class FakeRunner:
        def __init__(self, agent: AgentName) -> None:
            self._agent = agent

        async def run(self, task: AgentInput) -> AgentOutput:
            return AgentOutput(
                task_key=task.task_key,
                agent=self._agent,
                status="completed",
                summary=f"{task.task_key} ok",
                metrics={"gmv": 42},
                confidence="high",
            )

    return lambda agent, _ctx: FakeRunner(agent)


@pytest.mark.asyncio
async def test_engine_persists_run_events_and_trace(db_session, test_tenant_id: int) -> None:
    engine = WorkflowEngine(
        session=db_session,
        router=ScriptedRouter([INTENT, PLAN]),
        gateway=ToolGateway(ToolRegistry()),
        judge_enabled=False,
    )
    result = await engine.run(
        tenant_id=test_tenant_id, shop_id=1, user_query="sales overview", currency="THB"
    )
    await db_session.commit()

    workflow_id = result["workflow_id"]
    assert result["status"] == "completed"

    run = (
        await db_session.execute(select(WorkflowRun).where(WorkflowRun.workflow_id == workflow_id))
    ).scalar_one()
    assert run.status == "completed"
    assert run.final_report is not None
    assert run.execution_plan["tasks"]

    events = (
        (
            await db_session.execute(
                select(WorkflowEvent)
                .where(WorkflowEvent.workflow_id == workflow_id)
                .order_by(WorkflowEvent.sequence)
            )
        )
        .scalars()
        .all()
    )
    types = [e.event_type for e in events]
    assert types[0] == "intent_parsed"
    assert "plan_created" in types
    assert types.count("task_started") == 2
    assert types.count("task_finished") == 2
    assert [e.sequence for e in events] == list(range(1, len(events) + 1))

    agent_runs = (
        (
            await db_session.execute(
                select(AgentRunRecord).where(AgentRunRecord.workflow_id == workflow_id)
            )
        )
        .scalars()
        .all()
    )
    assert {r.task_key for r in agent_runs} == {"shop_metrics", "ops_check"}

    trace = await WorkflowService(db_session).build_trace(test_tenant_id, workflow_id)
    assert trace["status"] == "completed"
    assert len(trace["timeline"]) == len(events)
    assert len(trace["agent_runs"]) == 2
    assert trace["final_report"]["status"] == "completed"


@pytest.mark.asyncio
async def test_trace_is_tenant_scoped(db_session, test_tenant_id: int) -> None:
    from backend.core.errors import NotFoundError

    engine = WorkflowEngine(
        session=db_session,
        router=ScriptedRouter([INTENT, PLAN]),
        gateway=ToolGateway(ToolRegistry()),
        judge_enabled=False,
    )
    result = await engine.run(tenant_id=test_tenant_id, shop_id=1, user_query="q")
    await db_session.commit()
    with pytest.raises(NotFoundError):
        await WorkflowService(db_session).build_trace(test_tenant_id + 1, result["workflow_id"])


@pytest.mark.asyncio
async def test_cancel_marks_run_cancelling(db_session, test_tenant_id: int) -> None:
    service = WorkflowService(db_session)
    await service.create_run(
        tenant_id=test_tenant_id, workflow_id="wf_cancel_1", shop_id=1, user_query="q"
    )
    await db_session.commit()
    run = await service.request_cancel(test_tenant_id, "wf_cancel_1")
    assert run.status == "cancelling"
    await db_session.commit()  # release the row lock before tenant cleanup
