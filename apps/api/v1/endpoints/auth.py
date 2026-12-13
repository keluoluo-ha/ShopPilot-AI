"""TikTok Shop OAuth endpoints (authorize + callback).

Authorization flow:
1. `GET /auth/tiktok/authorize?shop_external_id=...` returns the provider URL
   and stores a single-use `state` in Redis.
2. The seller approves, the provider redirects to the callback with `code`.
3. `GET /auth/tiktok/callback?code=...&state=...` exchanges the code and stores
   encrypted tokens in `shop_authorizations`.

Tenant resolution is a temporary `X-Tenant-ID` header until JWT auth lands.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import get_settings
from backend.core.db import get_session
from backend.core.errors import AuthenticationError, NotFoundError
from backend.core.response import ApiResponse
from backend.integrations.tiktok_shop.auth_store import get_or_create_shop, save_tokens
from backend.integrations.tiktok_shop.factory import get_oauth_client, get_tiktok_shop_adapter
from backend.integrations.tiktok_shop.oauth_state import consume_state, issue_state
from database.models.identity import Shop

router = APIRouter(prefix="/auth/tiktok", tags=["auth"])


def get_tenant_id(x_tenant_id: int | None = Header(default=None)) -> int:
    """Temporary tenant header; replaced by JWT claims in a later phase."""
    if x_tenant_id is None:
        raise AuthenticationError("X-Tenant-ID header is required until JWT auth is enabled")
    return x_tenant_id


@router.get("/authorize")
async def authorize(
    tenant_id: int = Depends(get_tenant_id),
    shop_external_id: str | None = Query(default=None),
) -> ApiResponse[dict[str, str]]:
    state = await issue_state(tenant_id=tenant_id, shop_external_id=shop_external_id)
    url = get_oauth_client().authorization_url(state=state.state)
    return ApiResponse.ok({"authorization_url": url, "state": state.state})


@router.get("/callback")
async def callback(
    code: str = Query(min_length=1),
    state: str = Query(min_length=1),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[dict[str, object]]:
    stored = await consume_state(state)
    tokens = await get_oauth_client().exchange_code(code)

    shop_external_id = tokens.shop_external_id or stored.shop_external_id
    if not shop_external_id:
        raise NotFoundError("No shop could be identified from the OAuth response")

    shop = (
        await session.execute(
            select(Shop).where(
                Shop.tenant_id == stored.tenant_id,
                Shop.platform == "tiktok_shop",
                Shop.platform_shop_id == shop_external_id,
            )
        )
    ).scalar_one_or_none()

    adapter = get_tiktok_shop_adapter()
    if shop is None:
        # Only the mock adapter can describe a shop that was never created;
        # the real flow links authorization to an existing shop.
        info = await adapter.get_shop_info(shop_external_id)
        shop = await get_or_create_shop(
            session,
            tenant_id=stored.tenant_id,
            platform_shop_id=info.external_id,
            name=info.name,
            market=info.market,
            country_code=info.country_code,
            currency=info.currency,
            timezone=info.timezone,
            language=info.language,
            data_source=info.data_source,
        )

    auth = await save_tokens(session, tenant_id=stored.tenant_id, shop_id=shop.id, tokens=tokens)
    shop.authorization_status = "authorized"
    await session.commit()

    settings = get_settings()
    return ApiResponse.ok(
        {
            "shop_id": shop.id,
            "shop_external_id": shop.platform_shop_id,
            "authorization_id": auth.id,
            "access_expires_at": auth.access_expires_at.isoformat()
            if auth.access_expires_at
            else None,
            "demo_data": settings.tiktok_shop_provider.lower() != "real",
        }
    )
