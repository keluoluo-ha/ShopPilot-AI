"""Search factory: Bocha when an API key is set, otherwise the mock."""

from __future__ import annotations

from backend.core.config import get_settings
from backend.integrations.search.provider import (
    BochaSearchProvider,
    MockSearchProvider,
    SearchProvider,
)

_provider: SearchProvider | None = None


def get_search_provider() -> SearchProvider:
    global _provider
    if _provider is None:
        settings = get_settings()
        if settings.search_provider == "bocha" and settings.bocha_api_key:
            _provider = BochaSearchProvider(settings.bocha_api_key, settings.bocha_base_url)
        else:
            _provider = MockSearchProvider()
    return _provider


def reset_search_provider() -> None:
    global _provider
    _provider = None
