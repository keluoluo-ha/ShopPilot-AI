"""Models for the Phase 1 evaluation harness (benchmark cases and results)."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class CaseCategory(StrEnum):
    INTENT = "intent"
    BI_NUMERIC = "bi_numeric"
    PRODUCT_DIAGNOSIS = "product_diagnosis"
    REPORT_SECTION = "report_section"
    FAILURE_SCENARIO = "failure_scenario"
    CONTENT_GENERATION = "content_generation"


class ExpectedToolCall(BaseModel):
    tool: str
    agent: str
    expect_status: str = "ok"
    arguments: dict[str, Any] = Field(default_factory=dict)


class ExpectedOutcome(BaseModel):
    task_type: str | None = None
    task_keys: list[str] = Field(default_factory=list)
    agents: list[str] = Field(default_factory=list)
    completed: list[str] = Field(default_factory=list)
    failed: list[str] = Field(default_factory=list)
    status: str = "completed"
    sections: list[str] = Field(default_factory=list)
    metrics: dict[str, str] = Field(default_factory=dict)
    tool_calls: list[ExpectedToolCall] = Field(default_factory=list)
    required_strings: list[str] = Field(default_factory=list)
    forbidden_strings: list[str] = Field(default_factory=list)
    min_evidence_score: float = 0.5
    max_replans: int = 2


class JudgeVerdict(BaseModel):
    business_logic_valid: bool = True
    should_replan: bool = False
    groundedness_score: float = 1.0
    plan_quality_score: float = 1.0
    report_quality_score: float = 1.0
    feedback: str = "Recorded judge: deterministic checks passed."


class BenchmarkCase(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str
    category: CaseCategory
    query: str
    tenant_id: int = 1
    shop_id: int = 1
    market: str = "TH"
    currency: str = "THB"
    intent: dict[str, Any]
    plan: dict[str, Any]
    agent_outputs: dict[str, dict[str, Any]] = Field(default_factory=dict)
    expected: ExpectedOutcome
    judge: JudgeVerdict = Field(default_factory=JudgeVerdict)


class Check(BaseModel):
    name: str
    passed: bool
    expected: Any = None
    actual: Any = None
    detail: str = ""


class JudgeScore(BaseModel):
    source: str
    verdict: JudgeVerdict
    notes: str = ""


class CaseResult(BaseModel):
    case_id: str
    name: str
    category: CaseCategory
    passed: bool
    checks: list[Check] = Field(default_factory=list)
    metrics: dict[str, float] = Field(default_factory=dict)
    judge: JudgeScore | None = None
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_amount: float = 0.0
    error: str | None = None
    final_report: dict[str, Any] | None = None


class BenchmarkSummary(BaseModel):
    total: int
    passed: int
    failed: int
    pass_rate: float
    aggregate_metrics: dict[str, float] = Field(default_factory=dict)
    by_category: dict[str, dict[str, float]] = Field(default_factory=dict)
