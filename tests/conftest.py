"""Shared test fixtures."""

from decimal import Decimal

import pytest

from backend.services.model_router.providers.base import (
    ChatResult,
    Message,
    Usage,
)
from backend.services.model_router.registry import (
    AliasSpec,
    ModelConfig,
    ModelSpec,
    ProviderSpec,
)


@pytest.fixture
def model_config() -> ModelConfig:
    return ModelConfig(
        default_alias="fast",
        aliases={
            "fast": AliasSpec(primary="p/primary", fallback=["p/backup"]),
            "solo": AliasSpec(primary="p/primary", fallback=[]),
        },
        models={
            "p/primary": ModelSpec(
                provider="p",
                model="primary",
                price_per_1m_input=2.0,
                price_per_1m_output=8.0,
            ),
            "p/backup": ModelSpec(provider="p", model="backup"),
        },
        providers={"p": ProviderSpec(base_url_env="P_BASE_URL", api_key_env="P_API_KEY")},
    )


@pytest.fixture
def chat_result() -> ChatResult:
    return ChatResult(
        content="hello",
        usage=Usage(prompt_tokens=100, completion_tokens=50, total_tokens=150),
        provider="p",
        model="primary",
    )


@pytest.fixture
def user_message() -> list[Message]:
    return [Message(role="user", content="hi")]


@pytest.fixture
def money() -> Decimal:
    return Decimal("1234.5600")
