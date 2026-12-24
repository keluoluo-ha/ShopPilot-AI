from datetime import date

import pytest

from backend.agents.finance import finance_output, finance_period, requested_tools
from backend.orchestration.evaluator import evaluate_rules
from backend.orchestration.state import TimeRange


@pytest.mark.parametrize(
    ("query", "start", "end"),
    [
        ("本月结算", "2024-03-01", "2024-03-05"),
        ("上个月平台费用", "2024-02-01", "2024-02-29"),
        ("最近 7 天现金流", "2024-02-28", "2024-03-05"),
        ("昨天净收入", "2024-03-04", "2024-03-04"),
        ("2024年2月商品利润", "2024-02-01", "2024-02-29"),
        ("2024年2月3日至2024年2月7日结算", "2024-02-03", "2024-02-07"),
        ("2024-02-28 至 2024-02-29 财务报告", "2024-02-28", "2024-02-29"),
        ("2024-02-30 财务报告", None, None),
    ],
)
def test_explicit_dates_override_guesses(query: str, start: str | None, end: str | None) -> None:
    parsed = TimeRange(start=date(2000, 1, 1), end=date(2000, 1, 2))
    actual = finance_period(query, parsed, date(2024, 3, 5))
    assert actual.as_dict() == {"start": start, "end": end}


def test_fee_and_margin_request_includes_both_tools() -> None:
    assert requested_tools("本月平台费用和毛利") == ["get_fee_breakdown", "get_profit_by_product"]


def test_no_financial_amounts_or_rankings_without_evidence() -> None:
    period = TimeRange(start=date(2026, 11, 1), end=date(2026, 11, 2))
    output = finance_output(
        "test",
        period,
        {
            "get_profit_by_product": {
                "currency": "THB",
                "metrics": {"profit": 999},
                "items": [{"product_id": 1}],
                "evidence_refs": [],
            },
        },
    )
    assert output.finance and not output.finance.products and not output.metrics
    assert "999" not in output.model_dump_json()
    rules = evaluate_rules(
        results={"test": {"status": "completed", "metrics": {"profit": 999}}},
        task_agent={"test": "finance"},
        critical_tasks=set(),
        currency="THB",
    )
    assert not rules.task_completed and rules.should_replan
    assert "test.evidence" in rules.missing_information
