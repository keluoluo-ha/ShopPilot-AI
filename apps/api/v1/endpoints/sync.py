"""Sync endpoints: on-demand sync and daily aggregation.

The long-running work is exposed both synchronously here (for small demo
datasets and tests) and as Celery tasks (`backend.workers.tasks`).
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.v1.endpoints.auth import get_tenant_id
from backend.core.db import get_session
from backend.core.errors import NotFoundError
from backend.core.response import ApiResponse
from backend.integrations.tiktok_shop.factory import get_tiktok_shop_adapter
from backend.services.metrics.aggregator import aggregate_range
from backend.services.sync.service import RESOURCE_TYPES, SyncService
from database.models.identity import Shop
from database.repositories.base import ShopRepository

router = APIRouter(prefix="/sync", tags=["sync"])


async def _get_shop(session: AsyncSession, tenant_id: int, shop_id: int) -> Shop:
    shop = await ShopRepository(session, tenant_id).get(shop_id)
    if shop is None:
        raise NotFoundError(f"Shop {shop_id} not found")
    return shop


@router.post("/shops/{shop_id}")
async def sync_shop_resources(
    shop_id: int,
    resources: list[str] = Query(default=["products", "orders", "inventory", "returns"]),
    full: bool = Query(default=False),
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[dict[str, object]]:
    unknown = set(resources) - set(RESOURCE_TYPES)
    if unknown:
        raise NotFoundError(f"Unknown resources: {sorted(unknown)}")
    shop = await _get_shop(session, tenant_id, shop_id)
    service = SyncService(session, get_tiktok_shop_adapter(), tenant_id=tenant_id, shop=shop)

    results = []
    if "shop" in resources:
        results.append(await service.sync_shop())
    if "products" in resources:
        results.append(await service.sync_products(full=full))
    if "orders" in resources:
        results.append(await service.sync_orders(full=full))
    if "inventory" in resources:
        results.append(await service.sync_inventory(full=full))
    if "returns" in resources:
        results.append(await service.sync_returns(full=full))

    shop.authorization_status = "authorized"
    await session.commit()
    return ApiResponse.ok(
        {
            "shop_id": shop_id,
            "results": [
                {
                    "resource": r.resource_type,
                    "status": r.status,
                    "items": r.items_synced,
                    "error": r.error,
                }
                for r in results
            ],
        }
    )


@router.post("/shops/{shop_id}/aggregate")
async def aggregate_metrics(
    shop_id: int,
    start: date = Query(...),
    end: date = Query(...),
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[dict[str, object]]:
    if end < start:
        raise NotFoundError("end must be on or after start")
    shop = await _get_shop(session, tenant_id, shop_id)
    days = await aggregate_range(session, tenant_id=tenant_id, shop=shop, start=start, end=end)
    await session.commit()
    return ApiResponse.ok({"shop_id": shop_id, "days_aggregated": days})
