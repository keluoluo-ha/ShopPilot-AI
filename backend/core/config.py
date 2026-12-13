"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "SellerOS"
    app_env: str = "dev"
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:3000"

    database_url: str = Field(
        default="postgresql+asyncpg://selleros:selleros@localhost:5432/selleros"
    )
    redis_url: str = "redis://localhost:6379/0"

    model_config_path: Path = Path("config/models.yaml")
    llm_default_alias: str = "fast"

    tiktok_shop_provider: str = "mock"
    tiktok_shop_demo_now: str = "2026-12-01T00:00:00+08:00"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_dev(self) -> bool:
        return self.app_env in {"dev", "local", "test"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
