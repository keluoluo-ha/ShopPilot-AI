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
    metrics_config_dir: Path = Path("config/metrics")
    llm_default_alias: str = "fast"
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_api_key: str = ""

    tiktok_shop_provider: str = "mock"
    tiktok_shop_demo_now: str = "2026-12-01T00:00:00+08:00"
    tiktok_shop_app_key: str = ""
    tiktok_shop_app_secret: str = ""
    tiktok_shop_redirect_uri: str = "http://localhost:8000/api/v1/auth/tiktok/callback"
    tiktok_shop_authorize_url: str = ""
    tiktok_shop_token_url: str = ""
    tiktok_shop_api_base_url: str = ""
    oauth_state_ttl_seconds: int = 600

    token_encryption_key: str = ""
    jwt_secret: str = ""
    tiktok_shop_endpoints_file: Path = Path("config/tiktok_shop_endpoints.yaml")

    search_provider: str = "mock"
    tavily_api_key: str = ""
    tavily_base_url: str = "https://api.tavily.com"
    bocha_api_key: str = ""
    bocha_base_url: str = "https://api.bocha.cn"

    notification_provider: str = "mock"
    feishu_webhook_url: str = ""
    reports_config_file: Path = Path("config/reports.yaml")
    dashboard_base_url: str = "http://localhost:3000"
    handbook_path: Path = Path("docs/knowledge/TK运营手册.md")

    video_provider: str = "mock"
    seedance_api_key: str = Field(default="", repr=False)
    seedance_model: str = ""
    seedance_base_url: str = "https://ark.cn-beijing.volces.com/api/v3"
    seedance_create_path: str = "/contents/generations/tasks"
    seedance_query_path: str = "/contents/generations/tasks/{id}"
    seedance_poll_seconds: float = Field(default=5, ge=1, le=60)
    seedance_timeout_seconds: int = Field(default=1800, ge=1, le=86400)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_dev(self) -> bool:
        return self.app_env in {"dev", "local", "test"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
