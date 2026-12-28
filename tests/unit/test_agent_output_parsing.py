"""Unit checks for AgentOutput parsing resilience against real LLM output variants."""

from __future__ import annotations

import json
from decimal import Decimal

from backend.agents.runtime import _parse_output
from backend.orchestration.state import AgentName


def test_parse_output_normalizes_invalid_source_type_and_priority() -> None:
    raw = {
        "summary": "No data in requested window",
        "findings": [
            {
                "claim": "Returns feed is empty for April",
                "evidence_refs": "tool:get_returns",
                "source_type": "unverified_inference",
            },
            {
                "finding": "Inventory healthy",
                "evidence": "tool:get_inventory",
                "source_type": {"type": "TOOL"},
            },
            "Plain string finding",
        ],
        "metrics": {"return_rate": "4.91", "currency": "THB"},
        "recommendations": [
            {"action": "Re-run with actual dates", "priority": "URGENT"},
            {"title": "Check data coverage", "priority": {"level": "high"}},
            "Plain string recommendation",
        ],
        "confidence": "low",
    }
    output = _parse_output(
        f"```json\n{json.dumps(raw, ensure_ascii=False)}\n```",
        task_key="return_risk_analysis",
        agent=AgentName.OPERATIONS,
    )
    assert output is not None
    assert output.status == "completed"
    assert output.confidence == "low"
    assert [f.source_type for f in output.findings] == ["model", "tool", "model"]
    assert output.findings[0].evidence_refs == ["tool:get_returns"]
    assert output.findings[1].evidence_refs == ["tool:get_inventory"]
    assert [r.priority for r in output.recommendations] == ["medium", "high", "medium"]
    assert len(output.recommendations) == 3
    assert output.metrics == {"return_rate": Decimal("4.91")}


def test_parse_output_tolerates_non_list_containers() -> None:
    raw = {
        "summary": {"text": "Empty window"},
        "findings": None,
        "metrics": [],
        "recommendations": "Check dates",
        "confidence": {"level": "medium"},
    }
    output = _parse_output(
        json.dumps(raw), task_key="return_risk_analysis", agent=AgentName.OPERATIONS
    )
    assert output is not None
    assert output.summary == "Empty window"
    assert output.findings == []
    assert output.metrics == {}
    assert output.recommendations == []


def test_parse_output_rejects_freeform_markdown() -> None:
    assert (
        _parse_output(
            "## 执行结果\n无法完成分析：4 月无数据。",
            task_key="return_risk_analysis",
            agent=AgentName.OPERATIONS,
        )
        is None
    )
