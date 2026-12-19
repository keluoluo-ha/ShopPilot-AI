"""Video provider factory: real providers only when fully configured, else mock."""

from __future__ import annotations

from backend.core.config import get_settings
from backend.integrations.video import MockVideoProvider, VideoProvider
from backend.integrations.video.seedance import SeedanceVideoProvider

_provider: VideoProvider | None = None


def get_video_provider() -> VideoProvider:
    global _provider
    if _provider is None:
        settings = get_settings()
        if settings.video_provider.strip().lower() == "seedance" and all(
            value.strip()
            for value in (
                settings.seedance_api_key,
                settings.seedance_model,
                settings.seedance_base_url,
                settings.seedance_create_path,
                settings.seedance_query_path,
            )
        ):
            _provider = SeedanceVideoProvider(settings)
        else:
            _provider = MockVideoProvider()
    return _provider


def reset_video_provider() -> None:
    global _provider
    _provider = None
