"""Shared database fixtures for integration tests (requires Docker PostgreSQL).

Services under test commit their own transactions, so each test uses a fresh
random tenant id and a teardown deletes every row belonging to that tenant.
The demo seed (tenant 1) is never touched.

pytest-asyncio creates a new event loop per test, so the global engine cannot
be reused across tests. Cleanup uses its own short-lived engine instead.
"""

import random
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from backend.core.config import get_settings
from backend.core.db import dispose_engine, get_session_factory

# Child tables first so foreign keys are satisfied.
_TENANT_TABLES = [
    "order_items",
    "returns",
    "inventory",
    "orders",
    "product_skus",
    "products",
    "daily_product_metrics",
    "daily_shop_metrics",
    "sync_jobs",
    "webhook_events",
    "shop_authorizations",
    "shops",
    "workflow_events",
    "workflow_runs",
    "agent_runs",
    "tool_call_records",
    "evaluation_records",
    "notification_deliveries",
    "insight_reports",
]


async def _cleanup_tenant(tenant_id: int) -> None:
    engine = create_async_engine(get_settings().database_url)
    try:
        async with engine.begin() as connection:
            for table in _TENANT_TABLES:
                await connection.execute(
                    text(f"DELETE FROM {table} WHERE tenant_id = :tenant_id"),
                    {"tenant_id": tenant_id},
                )
    finally:
        await engine.dispose()


@pytest.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    async with get_session_factory()() as session:
        yield session
    # Each test runs in a new event loop; drop the pooled connections so the
    # next test creates an engine bound to its own loop.
    await dispose_engine()


@pytest.fixture
async def test_tenant_id() -> AsyncIterator[int]:
    tenant_id = random.randint(10_000, 2_000_000_000)
    await _cleanup_tenant(tenant_id)
    yield tenant_id
    await _cleanup_tenant(tenant_id)
