"""Unit tests: daily report building rules.

- A day without aggregated metrics is `unavailable`, never zero.
- Alerts only fire on real values with a real baseline.
- Sections always include the KPI block with explicit unavailable markers.
"""

from backend.services.reports.builder import (
    build_report_sections,
    detect_alerts,
    summarize,
)
from backend.services.reports.config import AlertThresholds

THRESHOLDS = AlertThresholds(gmv_drop_pct=30, return_rate_pct=10, low_stock_threshold=5)

UNAVAILABLE = {
    "date": "2026-12-15",
    "currency": "THB",
    "gmv": "unavailable",
    "net_revenue": "unavailable",
    "paid_orders": "unavailable",
    "refund_amount": "unavailable",
    "return_rate": "unavailable",
    "aov": "unavailable",
    "available": False,
}

HEALTHY = {
    "date": "2026-12-15",
    "currency": "THB",
    "gmv": 1000.0,
    "net_revenue": 900.0,
    "paid_orders": 20,
    "refund_amount": 10.0,
    "return_rate": 0.05,
    "aov": 50.0,
    "available": True,
}


def test_unavailable_day_never_reports_zero() -> None:
    alerts = detect_alerts(UNAVAILABLE, baseline=None, low_stock=0, thresholds=THRESHOLDS)
    assert alerts == []
    assert "unavailable" in summarize(UNAVAILABLE, alerts)


def test_no_alerts_without_baseline_even_if_gmv_is_low() -> None:
    metrics = {**HEALTHY, "gmv": 10.0}
    assert detect_alerts(metrics, baseline=None, low_stock=0, thresholds=THRESHOLDS) == []


def test_gmv_drop_alert_requires_baseline() -> None:
    metrics = {**HEALTHY, "gmv": 500.0}
    alerts = detect_alerts(metrics, baseline=1000.0, low_stock=0, thresholds=THRESHOLDS)
    assert [a["type"] for a in alerts] == ["gmv_drop"]
    assert alerts[0]["value"] == 50.0


def test_return_rate_and_low_stock_alerts() -> None:
    metrics = {**HEALTHY, "return_rate": 0.2}
    alerts = detect_alerts(metrics, baseline=1000.0, low_stock=7, thresholds=THRESHOLDS)
    assert {a["type"] for a in alerts} == {"return_rate", "low_stock"}


def test_sections_include_kpi_rows_with_unavailable_markers() -> None:
    sections = build_report_sections(metrics=UNAVAILABLE, alerts=[], agent_sections=[])
    kpi = next(s for s in sections if s["key"] == "kpi")
    assert kpi["data_source"] == "daily_shop_metrics"
    values = {row["label"]: row["value"] for row in kpi["rows"]}
    assert values["GMV"] == "unavailable"
    assert all(v == "unavailable" for v in values.values())
