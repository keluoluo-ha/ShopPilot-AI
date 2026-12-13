"""OAuth 2.0 state handling: issue, store in Redis, consume once.

The state value is random, single-use and short-lived, which protects the
callback from CSRF and replay.
"""

from __future__ import annotations

import json
import secrets
from dataclasses import asdict, dataclass

from backend.core.config import get_settings
from backend.core.errors import ValidationError
from backend.core.redis import get_redis

_KEY_PREFIX = "oauth:state:tiktok:"


@dataclass(frozen=True)
class OAuthState:
    state: str
    tenant_id: int
    shop_external_id: str | None = None
    redirect_to: str | None = None


def new_state() -> str:
    return secrets.token_urlsafe(32)


async def issue_state(
    *, tenant_id: int, shop_external_id: str | None = None, redirect_to: str | None = None
) -> OAuthState:
    payload = OAuthState(
        state=new_state(),
        tenant_id=tenant_id,
        shop_external_id=shop_external_id,
        redirect_to=redirect_to,
    )
    await get_redis().set(
        _KEY_PREFIX + payload.state,
        json.dumps(asdict(payload)),
        ex=get_settings().oauth_state_ttl_seconds,
    )
    return payload


async def consume_state(state: str) -> OAuthState:
    """Fetch and delete the stored state; raises if missing, expired or reused."""
    key = _KEY_PREFIX + state
    raw = await get_redis().get(key)
    if raw is None:
        raise ValidationError("OAuth state is invalid, expired or already used")
    await get_redis().delete(key)
    data = json.loads(raw)
    return OAuthState(
        state=data["state"],
        tenant_id=int(data["tenant_id"]),
        shop_external_id=data.get("shop_external_id"),
        redirect_to=data.get("redirect_to"),
    )
