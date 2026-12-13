"""Celery tasks.

Tasks are thin wrappers: they open a DB session, resolve the shop, and call
the same service functions used by the HTTP API. The core logic is testable
without a broker.
"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from datetime import date
from typing import Any

from backend.core.db import dispose_engine, get_session_factory
from backend.integrations.tiktok_shop.factory import get_tiktok_shop_adapter
from backend.services.metrics.aggregator import aggregate_shop_day
from backend.services.sync.service import SyncService
from backend.workers.celery_app import celery_app
from database.models.identity import Shop


def _run[T](coro: Coroutine[Any, Any, T]) -> T:
    """Run an async coroutine from a synchronous Celery worker."""
    return asyncio.run(coro)


async def _load_shop(tenant_id: int, shop_id: int) -> Shop:
    async with get_session_factory()() as session:
        shop = await session.get(Shop, shop_id)
        if shop is None or shop.tenant_id != tenant_id:
            raise ValueError(f"Shop {shop_id} not found for tenant {tenant_id}")
        return shop


async def _sync(tenant_id: int, shop_id: int, resources: list[str], full: bool) -> dict[str, Any]:
    shop = await _load_shop(tenant_id, shop_id)
    async with get_session_factory()() as session:
        service = SyncService(session, get_tiktok_shop_adapter(), tenant_id=tenant_id, shop=shop)
        results = []
        for resource in resources:
            match resource:
                case "shop":
                    results.append(await service.sync_shop())
                case "products":
                    results.append(await service.sync_products(full=full))
                case "orders":
                    results.append(await service.sync_orders(full=full))
                case "inventory":
                    results.append(await service.sync_inventory(full=full))
                case "returns":
                    results.append(await service.sync_returns(full=full))
                case _:
                    raise ValueError(f"Unknown resource: {resource}")
    await dispose_engine()
    return {
        "shop_id": shop_id,
        "results": [
            {"resource": r.resource_type, "items": r.items_synced, "status": r.status}
            for r in results
        ],
    }


@celery_app.task(name="selleros.sync_shop")  # type: ignore[untyped-decorator]
def sync_shop_task(
    tenant_id: int, shop_id: int, resources: list[str] | None = None, full: bool = False
) -> dict[str, Any]:
    return _run(
        _sync(tenant_id, shop_id, resources or ["products", "orders", "inventory", "returns"], full)
    )


async def _aggregate(tenant_id: int, shop_id: int, day: date) -> dict[str, Any]:
    shop = await _load_shop(tenant_id, shop_id)
    async with get_session_factory()() as session:
        result = await aggregate_shop_day(session, tenant_id=tenant_id, shop=shop, day=day)
        await session.commit()
    await dispose_engine()
    return result


@celery_app.task(name="selleros.aggregate_daily_metrics")  # type: ignore[untyped-decorator]
def aggregate_daily_metrics_task(tenant_id: int, shop_id: int, day: str) -> dict[str, Any]:
    return _run(_aggregate(tenant_id, shop_id, date.fromisoformat(day)))
