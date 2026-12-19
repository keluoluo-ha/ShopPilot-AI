"""Benchmark harness tests: 50+ cases, deterministic checks and report output."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.evaluation.cases import BENCHMARK_CASES
from backend.evaluation.harness import run_case, summarize, write_report
from backend.evaluation.models import CaseCategory


@pytest.mark.asyncio
async def test_benchmark_has_at_least_50_cases_across_all_categories() -> None:
    assert len(BENCHMARK_CASES) >= 50
    assert len({c.id for c in BENCHMARK_CASES}) == len(BENCHMARK_CASES)
    assert {c.category for c in BENCHMARK_CASES} == set(CaseCategory)


@pytest.mark.asyncio
async def test_all_benchmark_cases_pass(tmp_path: Path) -> None:
    results = []
    for case in BENCHMARK_CASES:
        result = await run_case(case)
        assert result.passed, f"{case.id}: " + ", ".join(
            c.name for c in result.checks if not c.passed
        )
        results.append(result)

    summary = summarize(results)
    assert summary.total == len(BENCHMARK_CASES)
    assert summary.passed == summary.total
    assert summary.failed == 0
    assert summary.pass_rate == 1.0
    assert summary.by_category.keys() == {c.value for c in CaseCategory}

    path = tmp_path / "benchmark.json"
    write_report(results, summary, path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["summary"]["total"] == summary.total
    assert len(payload["cases"]) == summary.total
    assert path.with_suffix(".md").exists()
