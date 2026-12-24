"""Semantic layer endpoints: metric catalog and safe read-only queries."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.v1.endpoints.auth import get_tenant_id
from backend.core.db import get_session
from backend.core.response import ApiResponse
from backend.services.metrics.finance import finance_preview
from backend.services.query.executor import DEFAULT_ROW_LIMIT, ReadOnlyQueryExecutor
from backend.services.semantic_layer.registry import get_registry

router = APIRouter(prefix="/metrics", tags=["metrics"])


class QueryRequest(BaseModel):
    sql: str = Field(min_length=1, max_length=20_000)
    limit: int = Field(default=DEFAULT_ROW_LIMIT, ge=1, le=5_000)


@router.get("")
async def list_metrics() -> ApiResponse[list[dict[str, Any]]]:
    return ApiResponse.ok(get_registry().describe())


@router.get("/finance")
async def finance_dashboard(
    shop_id: int | None = Query(default=None, ge=1),
    start: date | None = None,
    end: date | None = None,
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[dict[str, Any]]:
    return ApiResponse.ok(await finance_preview(session, tenant_id, shop_id, start, end))


@router.post("/query")
async def run_query(
    payload: QueryRequest,
    tenant_id: int = Depends(get_tenant_id),
    session: AsyncSession = Depends(get_session),
) -> ApiResponse[dict[str, Any]]:
    executor = ReadOnlyQueryExecutor(
        session, tenant_id=tenant_id, allowed_views=get_registry().views()
    )
    result = await executor.execute(payload.sql, limit=payload.limit)
    return ApiResponse.ok(
        {
            "columns": result.columns,
            "rows": result.rows,
            "row_count": result.row_count,
            "truncated": result.truncated,
        }
    )
