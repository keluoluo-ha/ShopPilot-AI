"""Phase 1 Benchmark CLI.

Runs recorded-LLM workflows through the real supervisor graph, applies
deterministic checks and prints/writes a benchmark report.

Usage:
    python -m scripts.benchmark --out artifacts/benchmark
    python -m scripts.benchmark --category bi_numeric
    python -m scripts.benchmark --case bm-001
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from backend.evaluation.harness import run_case, summarize, write_report
from backend.evaluation.models import CaseCategory


async def _main() -> int:
    parser = argparse.ArgumentParser(description="SellerOS Phase 1 Benchmark")
    parser.add_argument("--category", choices=[c.value for c in CaseCategory])
    parser.add_argument("--case")
    parser.add_argument("--out", default="artifacts/benchmark/report.json")
    args = parser.parse_args()

    from backend.evaluation.cases import BENCHMARK_CASES

    cases = BENCHMARK_CASES
    if args.category:
        cases = [c for c in cases if c.category.value == args.category]
    if args.case:
        cases = [c for c in cases if c.id == args.case]
    results = []
    for case in cases:
        result = await run_case(case)
        results.append(result)
        status = "PASS" if result.passed else "FAIL"
        print(f"[{status}] {case.id} {case.name}")
        if not result.passed:
            for check in result.checks:
                if not check.passed:
                    print(
                        f"    - {check.name}: expected={check.expected!r} actual={check.actual!r}"
                    )
            if result.error:
                print(f"    - error: {result.error}")
    summary = summarize(results)
    output = Path(args.out)
    write_report(results, summary, output)
    print(f"\nPassed {summary.passed}/{summary.total} ({summary.pass_rate:.1%})")
    print(f"Report: {output} / {output.with_suffix('.md')}")
    return 0 if summary.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
