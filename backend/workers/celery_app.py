"""Celery application for background jobs (sync, aggregation, reports)."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from celery import Celery  # type: ignore[import-untyped]
from celery.schedules import crontab  # type: ignore[import-untyped]

from backend.core.config import get_settings
from backend.services.reports.config import load_reports_config


def build_beat_schedule() -> dict[str, dict[str, object]]:
    """One daily report job per configured tenant/market.

    Schedules are declared in local shop time; Beat runs in UTC, so each entry
    is converted through the market timezone.
    """
    config = load_reports_config()
    timezone = ZoneInfo(config.default_timezone)
    schedule: dict[str, dict[str, object]] = {}
    for entry in config.schedules:
        reference = datetime(2026, 1, 15, entry.hour, entry.minute, tzinfo=timezone)
        utc = reference.astimezone(ZoneInfo("UTC"))
        schedule[f"daily-report-{entry.tenant_id}-{entry.market}"] = {
            "task": "selleros.generate_daily_report",
            "schedule": crontab(hour=utc.hour, minute=utc.minute),
            "kwargs": {"tenant_id": entry.tenant_id, "market": entry.market},
        }
    return schedule


def create_celery() -> Celery:
    settings = get_settings()
    app = Celery(
        "selleros",
        broker=settings.redis_url,
        backend=settings.redis_url,
        include=["backend.workers.tasks"],
    )
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        broker_connection_retry_on_startup=True,
        beat_schedule=build_beat_schedule(),
    )
    return app


celery_app = create_celery()
