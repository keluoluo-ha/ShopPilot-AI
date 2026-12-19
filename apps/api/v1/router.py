"""API v1 router aggregation."""

from fastapi import APIRouter

from apps.api.v1.endpoints import (
    auth,
    content,
    health,
    metrics,
    reports,
    shops,
    sync,
    webhooks,
    workflows,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(shops.router)
api_router.include_router(auth.router)
api_router.include_router(sync.router)
api_router.include_router(metrics.router)
api_router.include_router(webhooks.router)
api_router.include_router(workflows.router)
api_router.include_router(reports.router)
api_router.include_router(content.router)
