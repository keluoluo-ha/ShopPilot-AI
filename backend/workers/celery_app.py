"""Celery application for background jobs (sync, aggregation, reports)."""

from __future__ import annotations

from celery import Celery  # type: ignore[import-untyped]

from backend.core.config import get_settings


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
    )
    return app


celery_app = create_celery()
