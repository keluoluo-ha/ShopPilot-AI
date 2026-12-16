"""Notification adapter: Feishu webhook (text + card), mock when unconfigured.

The notifier only builds and sends payloads; persistence of every attempt is
handled by the report service so the audit trail lives in PostgreSQL.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx

TEXT = "text"
CARD = "card"


@dataclass
class NotificationMessage:
    title: str
    body: str
    message_type: str = TEXT
    fields: list[tuple[str, str]] = field(default_factory=list)
    link: str | None = None


@dataclass
class NotificationResult:
    ok: bool
    provider_mode: str
    payload: dict[str, Any]
    response: dict[str, Any] | None = None
    error: str | None = None


def build_payload(message: NotificationMessage) -> dict[str, Any]:
    """Feishu webhook payload for text and interactive card messages."""
    if message.message_type == CARD:
        elements: list[dict[str, Any]] = [{"tag": "markdown", "content": message.body}]
        for label, value in message.fields:
            elements.append(
                {
                    "tag": "div",
                    "fields": [
                        {
                            "is_short": True,
                            "text": {"tag": "lark_md", "content": f"**{label}**\n{value}"},
                        }
                    ],
                }
            )
        if message.link:
            elements.append(
                {
                    "tag": "action",
                    "actions": [
                        {
                            "tag": "button",
                            "text": {"tag": "plain_text", "content": "Open SellerOS"},
                            "url": message.link,
                            "type": "primary",
                        }
                    ],
                }
            )
        return {
            "msg_type": "interactive",
            "card": {
                "config": {"wide_screen_mode": True},
                "header": {
                    "title": {"tag": "plain_text", "content": message.title},
                    "template": "blue",
                },
                "elements": elements,
            },
        }
    lines = [f"【{message.title}】", message.body]
    lines.extend(f"{label}: {value}" for label, value in message.fields)
    if message.link:
        lines.append(message.link)
    return {"msg_type": "text", "content": {"text": "\n".join(lines)}}


class Notifier(ABC):
    name: str = "notifier"

    @abstractmethod
    async def send(self, message: NotificationMessage) -> NotificationResult: ...


class MockNotifier(Notifier):
    """Offline notifier: records the payload instead of sending it."""

    name = "mock"

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send(self, message: NotificationMessage) -> NotificationResult:
        payload = build_payload(message)
        self.sent.append(payload)
        return NotificationResult(
            ok=True,
            provider_mode="mock",
            payload=payload,
            response={"mock": True, "msg_type": payload["msg_type"]},
        )


class FeishuNotifier(Notifier):
    name = "feishu"

    def __init__(self, webhook_url: str, *, timeout: float = 15.0) -> None:
        self._webhook_url = webhook_url
        self._timeout = timeout

    async def send(self, message: NotificationMessage) -> NotificationResult:
        payload = build_payload(message)
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(self._webhook_url, json=payload)
                response.raise_for_status()
                data = response.json()
        except Exception as exc:  # noqa: BLE001 - delivery failures are recorded, not raised
            return NotificationResult(
                ok=False,
                provider_mode="feishu",
                payload=payload,
                error=f"{type(exc).__name__}: {exc}",
            )
        # Feishu returns {"code": 0} (or legacy StatusCode) on success.
        code = data.get("code", data.get("StatusCode", 0))
        return NotificationResult(
            ok=code == 0,
            provider_mode="feishu",
            payload=payload,
            response=data,
            error=None if code == 0 else str(data),
        )
