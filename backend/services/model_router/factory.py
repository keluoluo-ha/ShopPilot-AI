"""Model router factory: one YAML-backed router per process."""

from __future__ import annotations

from backend.core.config import get_settings
from backend.services.model_router.router import ModelRouter

_router: ModelRouter | None = None


def get_model_router() -> ModelRouter:
    global _router
    if _router is None:
        _router = ModelRouter.from_yaml(get_settings().model_config_path)
    return _router


def set_model_router(router: ModelRouter | None) -> None:
    """Override the singleton (tests inject fakes here)."""
    global _router
    _router = router
