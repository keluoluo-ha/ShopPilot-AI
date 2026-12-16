"""Notification integrations (Feishu, mock)."""

from backend.integrations.notifications.factory import get_notifier
from backend.integrations.notifications.provider import (
    CARD,
    TEXT,
    FeishuNotifier,
    MockNotifier,
    NotificationMessage,
    NotificationResult,
    Notifier,
    build_payload,
)

__all__ = [
    "CARD",
    "TEXT",
    "FeishuNotifier",
    "MockNotifier",
    "NotificationMessage",
    "NotificationResult",
    "Notifier",
    "build_payload",
    "get_notifier",
]
