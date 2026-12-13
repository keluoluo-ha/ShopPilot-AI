"""Metric registry: process-wide access to the loaded definitions."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from backend.core.config import get_settings
from backend.services.semantic_layer.definitions import MetricDefinition, load_metric_files


class MetricRegistry:
    def __init__(self, metrics: list[MetricDefinition]) -> None:
        self._metrics = {m.name: m for m in metrics}

    def all(self) -> list[MetricDefinition]:
        return list(self._metrics.values())

    def get(self, name: str) -> MetricDefinition:
        try:
            return self._metrics[name]
        except KeyError as exc:
            raise KeyError(f"Unknown metric: {name}") from exc

    def views(self) -> set[str]:
        """Whitelisted views for the read-only query executor."""
        return {m.qualified_view for m in self._metrics.values()}

    def describe(self) -> list[dict[str, object]]:
        return [
            {
                "name": m.name,
                "label": m.label,
                "description": m.description,
                "view": m.qualified_view,
                "grain": m.grain,
                "sources": m.source_tables,
            }
            for m in self._metrics.values()
        ]


@lru_cache
def get_registry(directory: Path | None = None) -> MetricRegistry:
    settings = get_settings()
    return MetricRegistry(load_metric_files(directory or settings.metrics_config_dir))


def reset_registry() -> None:
    get_registry.cache_clear()
