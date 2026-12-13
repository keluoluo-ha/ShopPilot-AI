"""OAuth persistence: encrypted tokens in `shop_authorizations`."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.crypto import decrypt_secret, encrypt_secret
from backend.integrations.tiktok_shop.oauth import OAuthTokenSet
from database.models.identity import Shop, ShopAuthorization


async def get_or_create_shop(
    session: AsyncSession,
    *,
    tenant_id: int,
    platform_shop_id: str,
    name: str,
    market: str,
    country_code: str,
    currency: str,
    timezone: str,
    language: str,
    data_source: str = "demo",
) -> Shop:
    shop = (
        await session.execute(
            select(Shop).where(
                Shop.tenant_id == tenant_id,
                Shop.platform == "tiktok_shop",
                Shop.platform_shop_id == platform_shop_id,
            )
        )
    ).scalar_one_or_none()
    if shop is None:
        shop = Shop(
            tenant_id=tenant_id,
            platform="tiktok_shop",
            platform_shop_id=platform_shop_id,
            name=name,
            market=market,
            country_code=country_code,
            currency=currency,
            timezone=timezone,
            language=language,
            data_source=data_source,
        )
        session.add(shop)
        await session.flush()
    return shop


async def save_tokens(
    session: AsyncSession,
    *,
    tenant_id: int,
    shop_id: int,
    tokens: OAuthTokenSet,
) -> ShopAuthorization:
    """Insert or update the shop's authorization row with encrypted tokens."""
    auth = (
        await session.execute(
            select(ShopAuthorization).where(
                ShopAuthorization.tenant_id == tenant_id,
                ShopAuthorization.shop_id == shop_id,
            )
        )
    ).scalar_one_or_none()
    values = {
        "access_token_enc": encrypt_secret(tokens.access_token),
        "refresh_token_enc": encrypt_secret(tokens.refresh_token),
        "token_type": tokens.token_type,
        "scope": tokens.scope,
        "access_expires_at": tokens.access_expires_at,
        "refresh_expires_at": tokens.refresh_expires_at,
        "last_refreshed_at": datetime.now(UTC),
    }
    if auth is None:
        auth = ShopAuthorization(tenant_id=tenant_id, shop_id=shop_id, **values)
        session.add(auth)
    else:
        for key, value in values.items():
            setattr(auth, key, value)
    await session.flush()
    return auth


def read_access_token(auth: ShopAuthorization) -> str:
    """Decrypt the stored access token (call this as late as possible)."""
    return decrypt_secret(auth.access_token_enc)


def read_refresh_token(auth: ShopAuthorization) -> str:
    return decrypt_secret(auth.refresh_token_enc)


def is_access_expired(auth: ShopAuthorization, *, skew_seconds: int = 60) -> bool:
    if auth.access_expires_at is None:
        return False
    expires = auth.access_expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    return expires.timestamp() - skew_seconds <= datetime.now(UTC).timestamp()
