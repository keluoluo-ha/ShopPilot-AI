"""Unit tests: Celery Beat schedule derivation from config/reports.yaml."""

from celery.schedules import crontab  # type: ignore[import-untyped]

from backend.workers.celery_app import build_beat_schedule


def test_beat_schedule_converts_local_times_to_utc() -> None:
    schedule = build_beat_schedule()
    # config/reports.yaml: TH 08:00 and VN 08:30 in Asia/Bangkok (UTC+7).
    th = schedule["daily-report-1-TH"]
    vn = schedule["daily-report-1-VN"]
    assert th["task"] == "selleros.generate_daily_report"
    assert th["kwargs"] == {"tenant_id": 1, "market": "TH"}
    # 08:00 Bangkok == 01:00 UTC; 08:30 == 01:30 UTC.
    assert isinstance(th["schedule"], crontab)
    assert th["schedule"].hour == {1}  # type: ignore[attr-defined]
    assert th["schedule"].minute == {0}  # type: ignore[attr-defined]
    assert vn["schedule"].hour == {1}  # type: ignore[attr-defined]
    assert vn["schedule"].minute == {30}  # type: ignore[attr-defined]
