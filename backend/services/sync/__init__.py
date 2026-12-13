"""Sync services: idempotent ingestion from TikTok Shop into PostgreSQL."""

from backend.services.sync.service import RESOURCE_TYPES, SyncResult, SyncService

__all__ = ["SyncService", "SyncResult", "RESOURCE_TYPES"]
