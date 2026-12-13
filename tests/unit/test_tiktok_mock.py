"""Unit tests for the Mock TikTok Shop adapter."""

import pytest

from backend.core.errors import NotFoundError
from backend.integrations.tiktok_shop.fixtures import demo_data
from backend.integrations.tiktok_shop.mock import MockTikTokShopAdapter
from backend.integrations.tiktok_shop.real import RealTikTokShopAdapter


@pytest.fixture
def adapter() -> MockTikTokShopAdapter:
    return MockTikTokShopAdapter()


async def test_shop_info_marked_as_demo(adapter: MockTikTokShopAdapter) -> None:
    shop = await adapter.get_shop_info("demo-shop-th-001")
    assert shop.market == "TH"
    assert shop.currency == "THB"
    assert shop.data_source == "demo"


async def test_unknown_shop_raises(adapter: MockTikTokShopAdapter) -> None:
    with pytest.raises(NotFoundError):
        await adapter.get_shop_info("nope")


async def test_products_are_deterministic(adapter: MockTikTokShopAdapter) -> None:
    first = await adapter.list_products("demo-shop-vn-001")
    second = await adapter.list_products("demo-shop-vn-001")
    assert [p.external_id for p in first.items] == [p.external_id for p in second.items]
    assert all(p.data_source == "demo" for p in first.items)


async def test_products_pagination(adapter: MockTikTokShopAdapter) -> None:
    page1 = await adapter.list_products("demo-shop-th-001", limit=5)
    assert len(page1.items) == 5
    assert page1.next_cursor is not None

    page2 = await adapter.list_products("demo-shop-th-001", cursor=page1.next_cursor, limit=5)
    ids1 = {p.external_id for p in page1.items}
    ids2 = {p.external_id for p in page2.items}
    assert ids1.isdisjoint(ids2)


async def test_orders_include_edges_cases(adapter: MockTikTokShopAdapter) -> None:
    statuses: set[str] = set()
    cursor = None
    while True:
        page = await adapter.list_orders("demo-shop-th-001", cursor=cursor, limit=100)
        statuses.update(o.status for o in page.items)
        cursor = page.next_cursor
        if cursor is None:
            break
    assert {"COMPLETED", "CANCELLED", "REFUNDED"} <= statuses


async def test_orders_time_filter(adapter: MockTikTokShopAdapter) -> None:
    start = demo_data.ANCHOR.replace(day=25)
    page = await adapter.list_orders("demo-shop-th-001", start=start, limit=100)
    assert all(o.ordered_at_utc >= start for o in page.items)


async def test_returns_match_refunded_orders(adapter: MockTikTokShopAdapter) -> None:
    returns = await adapter.list_returns("demo-shop-th-001", limit=100)
    assert all(r.status == "REFUNDED" for r in returns.items)
    assert returns.total and returns.total > 0


async def test_real_adapter_is_explicitly_not_configured() -> None:
    from backend.core.errors import NotConfiguredError

    real = RealTikTokShopAdapter()
    with pytest.raises(NotConfiguredError):
        await real.get_shop_info("any")
