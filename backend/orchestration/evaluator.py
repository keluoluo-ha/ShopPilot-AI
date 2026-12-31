"""Evaluator: deterministic checks first, then an optional LLM judge.

Deterministic rules (always run):
- every critical task completed
- no failed tasks
- numeric metrics are actually numeric
- every finding that cites a metric has at least one evidence ref
- all values share one currency (no cross-currency sums)

The LLM judge refines the verdict only if rules pass. Replanning is bounded by
MAX_REPLANS in the supervisor graph.
"""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from typing import Any

from backend.orchestration.state import EvaluationResult
from backend.services.model_router.providers.base import Message
from backend.services.model_router.router import ModelRouter

MIN_EVIDENCE_SCORE = 0.5
MIN_DATA_ACCURACY = 0.6


def _is_numeric(value: Any) -> bool:
    try:
        Decimal(str(value))
        return True
    except (InvalidOperation, ValueError):
        return False


def evaluate_rules(
    *,
    results: dict[str, dict[str, Any]],
    task_agent: dict[str, str],
    critical_tasks: set[str],
    currency: str,
) -> EvaluationResult:
    issues: list[str] = []
    missing: list[str] = []
    data_gaps: list[str] = []

    failed = [key for key, r in results.items() if r.get("status") != "completed"]
    if failed:
        issues.append(f"Tasks not completed: {', '.join(sorted(failed))}")
    for task in sorted(critical_tasks):
        if task not in results:
            missing.append(task)
            issues.append(f"Critical task missing: {task}")

    findings = 0
    grounded = 0
    currency_mismatch = False
    for key, result in results.items():
        metrics = result.get("metrics") or {}
        if not isinstance(metrics, dict):
            issues.append(f"Task {key}: metrics is not an object")
            continue
        for name, value in metrics.items():
            if not _is_numeric(value):
                issues.append(f"Task {key}: metric {name} is not numeric ({value!r})")
                continue
        if task_agent.get(key) == "finance":
            details = result.get("finance") or {}
            data_gaps.extend(f"{key}.{field}" for field in details.get("unavailable", {}))
            if (metrics or details.get("products")) and (
                not details.get("evidence_refs") or details.get("currency") in (None, "unavailable")
            ):
                missing.append(f"{key}.evidence")
                issues.append(f"Task {key}: financial data without evidence or currency")
        for finding in result.get("findings") or []:
            findings += 1
            if finding.get("evidence_refs"):
                grounded += 1
            elif finding.get("source_type") == "metric":
                issues.append(f"Task {key}: metric finding without evidence")
        result_currency = result.get("currency")
        if result_currency and currency and result_currency != currency:
            currency_mismatch = True

    if currency_mismatch:
        issues.append("Currency mismatch across task results")

    evidence_score = (grounded / findings) if findings else 1.0
    data_accuracy = 1.0 if not issues else max(0.0, 1.0 - 0.2 * len(issues))
    task_completed = not missing and not failed
    should_replan = bool(missing) or data_accuracy < MIN_DATA_ACCURACY
    feedback = "; ".join(issues) if issues else "All deterministic checks passed."
    if data_gaps and not issues:
        feedback = "已检查可用数据的来源和币种。缺失项已在财务报告中标明。"

    return EvaluationResult(
        task_completed=task_completed,
        data_accuracy=round(data_accuracy, 2),
        evidence_score=round(evidence_score, 2),
        business_logic_valid=not currency_mismatch,
        missing_information=missing + data_gaps,
        issues=issues,
        should_replan=should_replan or evidence_score < MIN_EVIDENCE_SCORE,
        feedback=feedback,
    )


async def evaluate_with_judge(
    *,
    router: ModelRouter,
    query: str,
    rules: EvaluationResult,
    results: dict[str, dict[str, Any]],
) -> EvaluationResult:
    """Refine a passing rule verdict with an LLM judge (bounded, best-effort)."""
    if not rules.task_completed:
        return rules
    summaries = "\n".join(
        f"- {key}: {r.get('summary', '')[:400]}" for key, r in sorted(results.items())
    )
    prompt = (
        "You are an evaluator. The user asked:\n"
        f"{query}\n\nAgent results:\n{summaries}\n\n"
        "Score business logic and groundedness. "
        "用简体中文填写 feedback。Return ONLY JSON: "
        '{"business_logic_valid": bool, "should_replan": bool, "feedback": str}'
    )
    try:
        reply = await router.chat("fast", [Message(role="user", content=prompt)])
        start, end = reply.content.find("{"), reply.content.rfind("}")
        data = json.loads(reply.content[start : end + 1]) if start != -1 else {}
    except Exception:  # noqa: BLE001 - judge failure never blocks the workflow
        return rules
    return rules.model_copy(
        update={
            "business_logic_valid": bool(
                data.get("business_logic_valid", rules.business_logic_valid)
            ),
            "should_replan": bool(data.get("should_replan", rules.should_replan)),
            "feedback": str(data.get("feedback", rules.feedback)),
        }
    )
