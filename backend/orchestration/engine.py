"""Orchestration engine: builds the supervisor graph and runs a workflow.

Owns the end-to-end flow:

1. persist the run record
2. stream graph updates, writing each event to `workflow_events`
3. persist agent runs, tool-call audit records and evaluations
4. store the final report and mark the run finished

The graph is compiled with the PostgreSQL checkpointer when a database is
available; otherwise it runs in-memory (tests, dry runs).
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.db import get_session_factory
from backend.orchestration.state import new_state
from backend.orchestration.supervisor import GraphRuntime, build_supervisor_graph
from backend.services.model_router.router import ModelRouter
from backend.services.workflows.service import WorkflowService
from backend.tools.gateway import ToolGateway
from database.models.workflow import (
    AgentRunRecord,
    EvaluationRecord,
    ToolCallRecordDB,
)

logger = structlog.get_logger(__name__)


class WorkflowEngine:
    def __init__(
        self,
        *,
        session: AsyncSession,
        router: ModelRouter,
        gateway: ToolGateway,
        checkpointer: Any | None = None,
        judge_enabled: bool = True,
    ) -> None:
        self._session = session
        self._router = router
        self._gateway = gateway
        self._checkpointer = checkpointer
        self._judge_enabled = judge_enabled
        self._workflows = WorkflowService(session)

    def _compile(self, runtime: GraphRuntime) -> Any:
        graph = build_supervisor_graph(runtime)
        if self._checkpointer is not None:
            return graph.compile(checkpointer=self._checkpointer)
        return graph.compile()

    async def start(
        self,
        *,
        tenant_id: int,
        shop_id: int,
        user_query: str,
        market: str = "",
        currency: str = "",
        user_id: int | None = None,
        workflow_id: str | None = None,
        conversation_id: str | None = None,
    ) -> str:
        workflow_id = workflow_id or f"wf_{uuid.uuid4().hex[:24]}"
        structlog.contextvars.bind_contextvars(workflow_id=workflow_id, tenant_id=tenant_id)
        logger.info(
            "flow_started",
            workflow_id=workflow_id,
            tenant_id=tenant_id,
            shop_id=shop_id,
            query=user_query,
        )
        await self._workflows.create_run(
            tenant_id=tenant_id,
            workflow_id=workflow_id,
            shop_id=shop_id,
            user_query=user_query,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        return workflow_id

    async def _event_sink(
        self, tenant_id: int, workflow_id: str
    ) -> Callable[[str, dict[str, Any]], Awaitable[None]]:
        async def sink(event: str, data: dict[str, Any]) -> None:
            logger.info("flow_event", workflow_id=workflow_id, event_name=event, data=data)
            await self._workflows.append_event(tenant_id, workflow_id, event, data)
            # Commit per event so the SSE stream sees progress while the run is live.
            await self._session.commit()

        return sink

    def _persist_branch_records(
        self, tenant_id: int, workflow_id: str, branch: dict[str, Any]
    ) -> None:
        """Turn a run_task update into durable agent-run and tool audit rows."""
        for task_key, result in (branch.get("agent_results") or {}).items():
            self._session.add(
                AgentRunRecord(
                    tenant_id=tenant_id,
                    workflow_id=workflow_id,
                    task_key=task_key,
                    agent=str(result.get("agent", "")),
                    status=str(result.get("status", "failed")),
                    summary=str(result.get("summary", ""))[:4000],
                    confidence=str(result.get("confidence", "medium")),
                    error=result.get("error"),
                )
            )

    def _persist_tool_calls(self, tenant_id: int, workflow_id: str) -> None:
        for record in self._gateway.audit_log:
            self._session.add(
                ToolCallRecordDB(
                    tenant_id=tenant_id,
                    workflow_id=workflow_id,
                    task_key=record.task_key,
                    agent=record.agent,
                    tool_name=record.tool_name,
                    status=record.status,
                    arguments=record.arguments,
                    result_preview=record.result_preview,
                    latency_ms=record.latency_ms,
                    error=record.error,
                )
            )
        self._gateway.audit_log.clear()

    async def run(
        self,
        *,
        tenant_id: int,
        shop_id: int,
        user_query: str,
        market: str = "",
        currency: str = "",
        user_id: int | None = None,
        workflow_id: str | None = None,
    ) -> dict[str, Any]:
        workflow_id = await self.start(
            tenant_id=tenant_id,
            shop_id=shop_id,
            user_query=user_query,
            market=market,
            currency=currency,
            user_id=user_id,
            workflow_id=workflow_id,
        )
        return await self._execute(
            tenant_id=tenant_id,
            shop_id=shop_id,
            user_query=user_query,
            market=market,
            currency=currency,
            user_id=user_id,
            workflow_id=workflow_id,
        )

    async def run_existing(
        self,
        *,
        tenant_id: int,
        workflow_id: str,
        shop_id: int,
        user_query: str,
        market: str = "",
        currency: str = "",
        user_id: int | None = None,
    ) -> dict[str, Any]:
        """Execute a workflow whose run record was already created by `start`."""
        return await self._execute(
            tenant_id=tenant_id,
            shop_id=shop_id,
            user_query=user_query,
            market=market,
            currency=currency,
            user_id=user_id,
            workflow_id=workflow_id,
        )

    async def _execute(
        self,
        *,
        tenant_id: int,
        workflow_id: str,
        shop_id: int,
        user_query: str,
        market: str,
        currency: str,
        user_id: int | None,
    ) -> dict[str, Any]:
        runtime = GraphRuntime(
            router=self._router,
            gateway=self._gateway,
            session=self._session,
            event_sink=await self._event_sink(tenant_id, workflow_id),
            judge_enabled=self._judge_enabled,
            task_session_factory=get_session_factory(),
        )
        graph = self._compile(runtime)
        initial = new_state(
            workflow_id=workflow_id,
            tenant_id=tenant_id,
            shop_id=shop_id,
            user_query=user_query,
            market=market,
            currency=currency,
            user_id=user_id,
        )
        config = {"configurable": {"thread_id": workflow_id}}
        final_state: dict[str, Any] = dict(initial)
        branch_records: list[dict[str, Any]] = []
        evaluations: list[dict[str, Any]] = []
        try:
            async for update in graph.astream(initial, config=config, stream_mode="updates"):
                for node, branch in update.items():
                    if not isinstance(branch, dict):
                        continue
                    final_state.update(branch)
                    if node == "run_task":
                        branch_records.append(branch)
                    if node == "evaluate":
                        evaluations.extend(branch.get("evaluation_results") or [])
            # Graph finished: persist records now, never while a flush is in progress.
            for branch in branch_records:
                self._persist_branch_records(tenant_id, workflow_id, branch)
            for attempt, evaluation in enumerate(evaluations):
                self._session.add(
                    EvaluationRecord(
                        tenant_id=tenant_id,
                        workflow_id=workflow_id,
                        attempt=attempt,
                        task_completed=bool(evaluation.get("task_completed")),
                        data_accuracy=float(evaluation.get("data_accuracy", 0)),
                        evidence_score=float(evaluation.get("evidence_score", 0)),
                        business_logic_valid=bool(evaluation.get("business_logic_valid")),
                        should_replan=bool(evaluation.get("should_replan")),
                        issues=list(evaluation.get("issues") or []),
                        feedback=str(evaluation.get("feedback", "")),
                    )
                )
            self._persist_tool_calls(tenant_id, workflow_id)
            await self._session.flush()
            report = final_state.get("final_report") or {}
            status = str(report.get("status", "failed")) if report else "failed"
            await self._workflows.finish_run(
                tenant_id,
                workflow_id,
                status=status,
                final_report=report or None,
                replan_count=int(final_state.get("replan_count", 0)),
                intent=final_state.get("intent") or {},
                execution_plan=final_state.get("execution_plan") or {},
            )
            logger.info(
                "flow_completed",
                workflow_id=workflow_id,
                status=status,
                replan_count=int(final_state.get("replan_count", 0)),
                agents=[r.get("agent") for r in final_state.get("agent_results", {}).values()],
            )
        except Exception as exc:  # noqa: BLE001 - the run is recorded as failed
            logger.exception("workflow_failed", workflow_id=workflow_id)
            self._persist_tool_calls(tenant_id, workflow_id)
            await self._workflows.finish_run(
                tenant_id, workflow_id, status="failed", error=f"{type(exc).__name__}: {exc}"
            )
            raise
        return {
            "workflow_id": workflow_id,
            "status": status,
            "final_report": report,
            "replan_count": int(final_state.get("replan_count", 0)),
        }

    async def resume(self, *, tenant_id: int, workflow_id: str) -> AsyncIterator[dict[str, Any]]:
        """Resume a checkpointed workflow (no-op input continues from the last checkpoint)."""
        if self._checkpointer is None:
            raise RuntimeError("Resuming requires a checkpointer")
        run = await self._workflows.get_run(tenant_id, workflow_id)
        runtime = GraphRuntime(
            router=self._router,
            gateway=self._gateway,
            session=self._session,
            event_sink=await self._event_sink(tenant_id, workflow_id),
            judge_enabled=self._judge_enabled,
            task_session_factory=get_session_factory(),
        )
        graph = self._compile(runtime)
        config = {"configurable": {"thread_id": workflow_id}}
        async for update in graph.astream(None, config=config, stream_mode="updates"):
            yield update
        await self._workflows.finish_run(tenant_id, workflow_id, status="completed")
        _ = run
