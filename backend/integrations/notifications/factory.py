"""Notifier factory: Feishu when a webhook is configured, mock otherwise."""

from __future__ import annotations

from backend.core.config import get_settings
from backend.integrations.notifications.provider import FeishuNotifier, MockNotifier, Notifier


def get_notifier() -> Notifier:
    settings = get_settings()
    if settings.notification_provider == "feishu" and settings.feishu_webhook_url:
        return FeishuNotifier(settings.feishu_webhook_url)
    return MockNotifier()
