"""Workflow service: run records, event timeline and trace assembly."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.errors import NotFoundError
from database.models.workflow import (
    AgentRunRecord,
    EvaluationRecord,
    ToolCallRecordDB,
    WorkflowEvent,
    WorkflowRun,
)

logger = structlog.get_logger(__name__)

TERMINAL_STATUSES = {"completed", "partial", "failed", "cancelled"}


class WorkflowService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._sequences: dict[str, int] = {}

    async def create_run(
        self,
        *,
        tenant_id: int,
        workflow_id: str,
        shop_id: int,
        user_query: str,
        user_id: int | None = None,
        conversation_id: str | None = None,
    ) -> WorkflowRun:
        run = WorkflowRun(
            tenant_id=tenant_id,
            workflow_id=workflow_id,
            conversation_id=conversation_id,
            shop_id=shop_id,
            user_id=user_id,
            status="running",
            user_query=user_query,
            intent={},
            execution_plan={},
        )
        self._session.add(run)
        await self._session.flush()
        return run

    async def get_run(self, tenant_id: int, workflow_id: str) -> WorkflowRun:
        run = (
            await self._session.execute(
                select(WorkflowRun).where(
                    WorkflowRun.tenant_id == tenant_id,
                    WorkflowRun.workflow_id == workflow_id,
                )
            )
        ).scalar_one_or_none()
        if run is None:
            raise NotFoundError(f"Workflow {workflow_id} not found")
        return run

    async def list_runs(
        self, tenant_id: int, *, limit: int = 20, conversation_id: str | None = None
    ) -> list[WorkflowRun]:
        query = select(WorkflowRun).where(WorkflowRun.tenant_id == tenant_id)
        if conversation_id:
            query = query.where(WorkflowRun.conversation_id == conversation_id)
        return list(
            (
                await self._session.execute(
                    query.order_by(WorkflowRun.started_at.desc()).limit(limit)
                )
            )
            .scalars()
            .all()
        )

    async def finish_run(
        self,
        tenant_id: int,
        workflow_id: str,
        *,
        status: str,
        final_report: dict[str, Any] | None = None,
        replan_count: int = 0,
        error: str | None = None,
        intent: dict[str, Any] | None = None,
        execution_plan: dict[str, Any] | None = None,
    ) -> None:
        run = await self.get_run(tenant_id, workflow_id)
        run.status = status
        run.finished_at = datetime.now(UTC)
        run.final_report = final_report
        run.replan_count = replan_count
        run.error = error
        if intent is not None:
            run.intent = intent
        if execution_plan is not None:
            run.execution_plan = execution_plan
        await self._session.flush()

    async def request_cancel(self, tenant_id: int, workflow_id: str) -> WorkflowRun:
        run = await self.get_run(tenant_id, workflow_id)
        if run.status not in TERMINAL_STATUSES:
            run.status = "cancelling"
            await self._session.flush()
        return run

    # ----------------------------------------------------------------- events
    async def append_event(
        self, tenant_id: int, workflow_id: str, event_type: str, payload: dict[str, Any]
    ) -> WorkflowEvent:
        if workflow_id not in self._sequences:
            current = (
                await self._session.execute(
                    select(func.coalesce(func.max(WorkflowEvent.sequence), 0)).where(
                        WorkflowEvent.workflow_id == workflow_id
                    )
                )
            ).scalar_one()
            self._sequences[workflow_id] = int(current)
        self._sequences[workflow_id] += 1
        event = WorkflowEvent(
            tenant_id=tenant_id,
            workflow_id=workflow_id,
            sequence=self._sequences[workflow_id],
            event_type=event_type,
            payload=payload,
        )
        self._session.add(event)
        await self._session.flush()
        return event

    async def get_run_status(self, tenant_id: int, workflow_id: str) -> str:
        """Read the status column directly so polling never sees a stale ORM instance."""
        status = (
            await self._session.execute(
                select(WorkflowRun.status).where(
                    WorkflowRun.tenant_id == tenant_id,
                    WorkflowRun.workflow_id == workflow_id,
                )
            )
        ).scalar_one_or_none()
        if status is None:
            raise NotFoundError(f"Workflow {workflow_id} not found")
        return str(status)

    async def list_events(self, tenant_id: int, workflow_id: str) -> list[WorkflowEvent]:
        return list(
            (
                await self._session.execute(
                    select(WorkflowEvent)
                    .where(
                        WorkflowEvent.tenant_id == tenant_id,
                        WorkflowEvent.workflow_id == workflow_id,
                    )
                    .order_by(WorkflowEvent.sequence)
                )
            )
            .scalars()
            .all()
        )

    async def list_events_after(
        self, tenant_id: int, workflow_id: str, after: int
    ) -> list[WorkflowEvent]:
        return list(
            (
                await self._session.execute(
                    select(WorkflowEvent)
                    .where(
                        WorkflowEvent.tenant_id == tenant_id,
                        WorkflowEvent.workflow_id == workflow_id,
                        WorkflowEvent.sequence > after,
                    )
                    .order_by(WorkflowEvent.sequence)
                )
            )
            .scalars()
            .all()
        )

    # ------------------------------------------------------------- trace view
    async def build_trace(self, tenant_id: int, workflow_id: str) -> dict[str, Any]:
        run = await self.get_run(tenant_id, workflow_id)
        events = await self.list_events(tenant_id, workflow_id)
        agent_runs = (
            (
                await self._session.execute(
                    select(AgentRunRecord).where(
                        AgentRunRecord.tenant_id == tenant_id,
                        AgentRunRecord.workflow_id == workflow_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        tool_calls = (
            (
                await self._session.execute(
                    select(ToolCallRecordDB)
                    .where(
                        ToolCallRecordDB.tenant_id == tenant_id,
                        ToolCallRecordDB.workflow_id == workflow_id,
                    )
                    .order_by(ToolCallRecordDB.id)
                )
            )
            .scalars()
            .all()
        )
        evaluations = (
            (
                await self._session.execute(
                    select(EvaluationRecord)
                    .where(
                        EvaluationRecord.tenant_id == tenant_id,
                        EvaluationRecord.workflow_id == workflow_id,
                    )
                    .order_by(EvaluationRecord.attempt)
                )
            )
            .scalars()
            .all()
        )
        tokens_in = sum(r.input_tokens for r in agent_runs)
        tokens_out = sum(r.output_tokens for r in agent_runs)
        return {
            "workflow_id": workflow_id,
            "status": run.status,
            "conversation_id": run.conversation_id,
            "user_query": run.user_query,
            "intent": run.intent,
            "execution_plan": run.execution_plan,
            "replan_count": run.replan_count,
            "final_report": run.final_report,
            "usage": {"input_tokens": tokens_in, "output_tokens": tokens_out},
            "timeline": [
                {"sequence": e.sequence, "event": e.event_type, "payload": e.payload}
                for e in events
            ],
            "agent_runs": [
                {
                    "task_key": r.task_key,
                    "agent": r.agent,
                    "status": r.status,
                    "model": r.model,
                    "input_tokens": r.input_tokens,
                    "output_tokens": r.output_tokens,
                    "latency_ms": r.latency_ms,
                    "confidence": r.confidence,
                    "summary": r.summary,
                    "error": r.error,
                }
                for r in agent_runs
            ],
            "tool_calls": [
                {
                    "task_key": t.task_key,
                    "agent": t.agent,
                    "tool": t.tool_name,
                    "status": t.status,
                    "arguments": t.arguments,
                    "result_preview": t.result_preview,
                    "evidence_refs": t.result_preview.get("evidence_refs", []),
                    "latency_ms": t.latency_ms,
                    "error": t.error,
                }
                for t in tool_calls
            ],
            "evaluations": [
                {
                    "attempt": e.attempt,
                    "task_completed": e.task_completed,
                    "data_accuracy": e.data_accuracy,
                    "evidence_score": e.evidence_score,
                    "business_logic_valid": e.business_logic_valid,
                    "should_replan": e.should_replan,
                    "issues": e.issues,
                    "feedback": e.feedback,
                }
                for e in evaluations
            ],
        }
