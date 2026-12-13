"""Demo shop read endpoints (Phase 1A: mocked data, clearly labeled)."""

from fastapi import APIRouter, HTTPException, Query, status

from backend.core.errors import NotFoundError
from backend.core.response import ApiResponse
from backend.integrations.tiktok_shop.factory import get_tiktok_shop_adapter
from backend.integrations.tiktok_shop.fixtures import demo_data
from backend.integrations.tiktok_shop.schemas import OrderInfo, ProductInfo, ShopInfo

router = APIRouter(prefix="/shops", tags=["shops"])


@router.get("")
async def list_shops() -> ApiResponse[dict[str, object]]:
    adapter = get_tiktok_shop_adapter()
    shops = [await adapter.get_shop_info(shop.external_id) for shop in demo_data.SHOPS]
    return ApiResponse.ok({"demo_data": True, "items": [s.model_dump() for s in shops]})


@router.get("/{shop_external_id}")
async def get_shop(shop_external_id: str) -> ApiResponse[ShopInfo]:
    try:
        shop = await get_tiktok_shop_adapter().get_shop_info(shop_external_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=exc.message) from exc
    return ApiResponse.ok(shop)


@router.get("/{shop_external_id}/products")
async def list_products(
    shop_external_id: str,
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
) -> ApiResponse[dict[str, object]]:
    adapter = get_tiktok_shop_adapter()
    page = await adapter.list_products(shop_external_id, cursor=cursor, limit=limit)
    return ApiResponse.ok(
        {
            "demo_data": True,
            "items": [p.model_dump(mode="json") for p in page.items],
            "next_cursor": page.next_cursor,
            "total": page.total,
        }
    )


@router.get("/{shop_external_id}/orders")
async def list_orders(
    shop_external_id: str,
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
) -> ApiResponse[dict[str, object]]:
    adapter = get_tiktok_shop_adapter()
    page = await adapter.list_orders(shop_external_id, cursor=cursor, limit=limit)
    return ApiResponse.ok(
        {
            "demo_data": True,
            "items": [o.model_dump(mode="json") for o in page.items],
            "next_cursor": page.next_cursor,
            "total": page.total,
        }
    )


__all__ = ["router", "ProductInfo", "OrderInfo"]
