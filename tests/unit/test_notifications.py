"""Unit tests: notification payloads and the mock notifier."""

import pytest

from backend.integrations.notifications.provider import (
    CARD,
    TEXT,
    MockNotifier,
    NotificationMessage,
    build_payload,
)


def test_text_payload_contains_title_body_and_fields() -> None:
    payload = build_payload(
        NotificationMessage(
            title="日报", body="今日 GMV 下降", message_type=TEXT, fields=[("市场", "TH")]
        )
    )
    assert payload["msg_type"] == "text"
    text = payload["content"]["text"]
    assert "日报" in text
    assert "今日 GMV 下降" in text
    assert "市场: TH" in text


def test_card_payload_is_interactive_with_fields_and_link() -> None:
    payload = build_payload(
        NotificationMessage(
            title="日报",
            body="GMV: 100",
            message_type=CARD,
            fields=[("市场", "TH"), ("GMV", "100")],
            link="http://localhost:3000/reports",
        )
    )
    assert payload["msg_type"] == "interactive"
    card = payload["card"]
    assert card["header"]["title"]["content"] == "日报"
    kinds = [element["tag"] for element in card["elements"]]
    assert "markdown" in kinds
    assert kinds.count("div") == 2
    assert "action" in kinds


@pytest.mark.asyncio
async def test_mock_notifier_records_payload_without_network() -> None:
    notifier = MockNotifier()
    result = await notifier.send(NotificationMessage(title="t", body="b"))
    assert result.ok is True
    assert result.provider_mode == "mock"
    assert notifier.sent == [result.payload]
