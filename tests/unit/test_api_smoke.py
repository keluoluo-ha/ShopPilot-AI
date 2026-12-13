"""API smoke tests using ASGI transport (no real server, no database)."""

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI

from apps.api.v1.endpoints import shops
from apps.api.v1.router import api_router


@pytest.fixture
def app() -> FastAPI:
    test_app = FastAPI()
    test_app.include_router(api_router, prefix="/api/v1")
    return test_app


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_list_shops_returns_demo_data(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/shops")
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 0
    assert body["data"]["demo_data"] is True
    markets = {item["market"] for item in body["data"]["items"]}
    assert markets == {"TH", "VN"}


async def test_products_endpoint_paginates(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/shops/demo-shop-th-001/products", params={"limit": 3})
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data["items"]) == 3
    assert data["next_cursor"] is not None


async def test_unknown_shop_returns_404(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/shops/does-not-exist")
    assert response.status_code == 404


def test_router_exposes_shops() -> None:
    assert shops.router is not None
