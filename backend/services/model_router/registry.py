"""Model configuration parsing and alias registry."""

from __future__ import annotations

from pathlib import Path

import yaml  # type: ignore[import-untyped]
from pydantic import BaseModel, Field


class ModelSpec(BaseModel):
    provider: str
    model: str
    supports_tools: bool = False
    supports_json_schema: bool = False
    context_window: int = 8192
    price_per_1m_input: float = 0
    price_per_1m_output: float = 0


class AliasSpec(BaseModel):
    primary: str
    fallback: list[str] = Field(default_factory=list)


class ProviderSpec(BaseModel):
    type: str = "openai_compatible"
    base_url_env: str
    api_key_env: str


class ModelConfig(BaseModel):
    default_alias: str = "fast"
    aliases: dict[str, AliasSpec]
    models: dict[str, ModelSpec]
    providers: dict[str, ProviderSpec]

    @classmethod
    def from_yaml(cls, path: Path) -> ModelConfig:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return cls.model_validate(data)

    def resolve(self, alias: str) -> list[str]:
        """Return [primary, *fallback] model keys for an alias."""
        spec = self.aliases.get(alias)
        if spec is None:
            raise KeyError(f"Unknown model alias: {alias}")
        return [spec.primary, *spec.fallback]

    def model(self, key: str) -> ModelSpec:
        try:
            return self.models[key]
        except KeyError as exc:
            raise KeyError(f"Unknown model key: {key}") from exc
