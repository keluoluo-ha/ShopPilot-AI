"""Shared workflow state, task models and reducers.

Reducers are the contract that makes parallel branches safe:

- dict fields merge per key (parallel agents write different task keys)
- list fields append (no concurrent write is ever lost)
- scalar fields are owned by the Supervisor node only
"""

from __future__ import annotations

import operator
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal, TypedDict

from pydantic import BaseModel, Field


# --------------------------------------------------------------------- reducers
def merge_dicts(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    """Merge two dicts; a later write to the same key wins."""
    return {**left, **right}


def unique_append(left: list[str], right: list[str]) -> list[str]:
    """Append without duplicates, preserving first-seen order."""
    seen = set(left)
    merged = list(left)
    for item in right:
        if item not in seen:
            seen.add(item)
            merged.append(item)
    return merged


# ----------------------------------------------------------------------- enums
class TaskStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class AgentName(StrEnum):
    SUPERVISOR = "supervisor"
    ANALYTICS = "analytics"
    PRODUCT = "product"
    RESEARCH = "research"
    OPERATIONS = "operations"
    CONTENT = "content"
    INFLUENCER = "influencer"
    ADS = "ads"
    FINANCE = "finance"


class RiskLevel(StrEnum):
    L0 = "L0"  # read-only
    L1 = "L1"  # draft / write to our own DB
    L2 = "L2"  # external write (requires approval)
    L3 = "L3"  # destructive (blocked by default)


Confidence = Literal["high", "medium", "low"]


# ---------------------------------------------------------------------- models
class TimeRange(BaseModel):
    start: date | None = None
    end: date | None = None

    def as_dict(self) -> dict[str, str | None]:
        return {
            "start": self.start.isoformat() if self.start else None,
            "end": self.end.isoformat() if self.end else None,
        }


class TaskNode(BaseModel):
    task_key: str
    agent: AgentName
    description: str
    dependencies: list[str] = Field(default_factory=list)
    status: TaskStatus = TaskStatus.PENDING
    attempt: int = 0
    max_attempts: int = 2
    timeout_seconds: int = 180
    critical: bool = False
    skill: str | None = None
    result_ref: dict[str, Any] | None = None
    error: dict[str, Any] | None = None


class Finding(BaseModel):
    claim: str
    evidence_refs: list[str] = Field(default_factory=list)
    source_type: Literal["metric", "tool", "web", "db", "model"] = "model"


class Recommendation(BaseModel):
    action: str
    rationale: str = ""
    priority: Literal["high", "medium", "low"] = "medium"


class AgentResultRef(BaseModel):
    agent: AgentName
    task_key: str
    run_id: str
    status: Literal["completed", "failed", "skipped"]
    summary: str
    artifact_ref: str | None = None
    confidence: Confidence = "medium"


class FinanceAnomaly(BaseModel):
    signal: str
    reason: str
    evidence_refs: list[str]


class FinanceDetails(BaseModel):
    """Additional read-only report fields kept separate from numeric metrics."""

    read_only: Literal[True] = True
    currency: str = "unavailable"
    time_range: TimeRange
    evidence_refs: list[str] = Field(default_factory=list)
    unavailable: dict[str, str] = Field(default_factory=dict)
    anomalies: list[FinanceAnomaly] = Field(default_factory=list)
    products: list[dict[str, Any]] = Field(default_factory=list)


class AgentOutput(BaseModel):
    """Structured output contract for every domain agent."""

    task_key: str
    agent: AgentName
    status: Literal["completed", "failed", "skipped"]
    summary: str
    findings: list[Finding] = Field(default_factory=list)
    metrics: dict[str, Decimal] = Field(default_factory=dict)
    recommendations: list[Recommendation] = Field(default_factory=list)
    finance: FinanceDetails | None = None
    confidence: Confidence = "medium"
    error: str | None = None


class AgentInput(BaseModel):
    auxiliary_skills: list[str] = Field(default_factory=list)
    workflow_id: str
    tenant_id: int
    shop_id: int
    market: str
    currency: str
    task_key: str
    description: str
    user_query: str = ""
    time_range: TimeRange = Field(default_factory=TimeRange)
    upstream_results: list[AgentResultRef] = Field(default_factory=list)
    skill: str | None = None


class EvaluationResult(BaseModel):
    task_completed: bool
    data_accuracy: float = 0.0
    evidence_score: float = 0.0
    business_logic_valid: bool = False
    missing_information: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    should_replan: bool = False
    feedback: str = ""


class Intent(BaseModel):
    task_type: str
    entities: dict[str, str] = Field(default_factory=dict)
    time_range: TimeRange = Field(default_factory=TimeRange)
    confidence: float = 0.0


# ----------------------------------------------------------------- state shape
class SellerOSState(TypedDict, total=False):
    workflow_id: str
    tenant_id: int
    user_id: int | None
    shop_id: int
    market: str
    currency: str
    user_query: str
    user_context: dict[str, Any]

    intent: dict[str, Any]
    execution_plan: dict[str, Any]
    task_dag: list[dict[str, Any]]
    active_tasks: Annotated[list[str], unique_append]
    completed_tasks: Annotated[list[str], unique_append]
    failed_tasks: Annotated[list[str], unique_append]

    agent_results: Annotated[dict[str, Any], merge_dicts]
    tool_calls: Annotated[list[dict[str, Any]], operator.add]
    evaluation_results: Annotated[list[dict[str, Any]], operator.add]
    evaluation_passed: bool

    retry_count: int
    replan_count: int
    requires_replanning: bool
    approval_status: str | None

    final_report: dict[str, Any] | None
    errors: Annotated[list[dict[str, Any]], operator.add]
    created_at: str
    updated_at: str


def new_state(
    *,
    workflow_id: str,
    tenant_id: int,
    shop_id: int,
    user_query: str,
    market: str = "",
    currency: str = "",
    user_id: int | None = None,
    user_context: dict[str, Any] | None = None,
) -> SellerOSState:
    """Initial state with all reducer fields empty and scalars set."""
    return SellerOSState(
        workflow_id=workflow_id,
        tenant_id=tenant_id,
        user_id=user_id,
        shop_id=shop_id,
        market=market,
        currency=currency,
        user_query=user_query,
        user_context=user_context or {},
        intent={},
        execution_plan={},
        task_dag=[],
        active_tasks=[],
        completed_tasks=[],
        failed_tasks=[],
        agent_results={},
        tool_calls=[],
        evaluation_results=[],
        evaluation_passed=False,
        retry_count=0,
        replan_count=0,
        requires_replanning=False,
        approval_status=None,
        final_report=None,
        errors=[],
        created_at="",
        updated_at="",
    )
