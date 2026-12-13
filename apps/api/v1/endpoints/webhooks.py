"""TikTok Shop webhook endpoint.

Security-first handling:
1. Verify the signature (HMAC-SHA256 of the raw body). In mock mode the
   signature header is optional for local testing.
2. Store the raw event in `webhook_events`, unique per `(provider, event id)`,
   so provider retries are idempotent.
3. Acknowledge quickly; processing happens asynchronously.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

import structlog
from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import get_settings
from backend.core.db import get_session
from backend.core.errors import AuthenticationError, ValidationError
from backend.core.response import ApiResponse
from database.models.integration import WebhookEvent

router = APIRouter(prefix="/webhooks", tags=["webhooks"])
logger = structlog.get_logger(__name__)

MAX_BODY_BYTES = 1_000_000
TIKTOK_TENANT_PLACEHOLDER = 0  # resolved from the event's shop once JWT auth lands


def verify_signature(raw_body: bytes, signature: str | None, secret: str) -> bool:
    if not signature or not secret:
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def extract_event_id(payload: dict[str, Any], header_id: str | None) -> str:
    if header_id:
        return header_id
    for key in ("event_id", "id", "webhook_id"):
        value = payload.get(key)
        if value:
            return str(value)
    raise ValidationError("Webhook payload has no event id")


def extract_event_type(payload: dict[str, Any]) -> str:
    for key in ("event_type", "type", "event"):
        value = payload.get(key)
        if value:
            return str(value)
    return "unknown"


@router.post("/tiktok-shop")
async def tiktok_shop_webhook(
    request: Request,
    session: AsyncSession = Depends(get_session),
    x_tiktok_signature: str | None = Header(default=None),
    x_event_id: str | None = Header(default=None),
) -> ApiResponse[dict[str, object]]:
    settings = get_settings()
    raw_body = await request.body()
    if len(raw_body) > MAX_BODY_BYTES:
        raise ValidationError("Webhook body too large")

    is_mock = settings.tiktok_shop_provider.lower() != "real"
    signature_valid = verify_signature(
        raw_body, x_tiktok_signature, settings.tiktok_shop_app_secret
    )
    if not signature_valid and not is_mock:
        raise AuthenticationError("Invalid webhook signature")

    try:
        payload: dict[str, Any] = json.loads(raw_body or b"{}")
    except json.JSONDecodeError as exc:
        raise ValidationError("Webhook body is not valid JSON") from exc

    event_id = extract_event_id(payload, x_event_id)
    event_type = extract_event_type(payload)

    existing = (
        await session.execute(
            select(WebhookEvent.id).where(
                WebhookEvent.provider == "tiktok_shop",
                WebhookEvent.external_event_id == event_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return ApiResponse.ok({"status": "duplicate", "event_id": event_id})

    session.add(
        WebhookEvent(
            tenant_id=TIKTOK_TENANT_PLACEHOLDER,
            provider="tiktok_shop",
            external_event_id=event_id,
            event_type=event_type,
            payload=payload,
            signature_valid=signature_valid,
            status="received",
        )
    )
    await session.commit()

    logger.info("webhook_received", event_id=event_id, event_type=event_type)
    return ApiResponse.ok({"status": "received", "event_id": event_id})


__all__ = ["router", "verify_signature", "extract_event_id", "extract_event_type"]
