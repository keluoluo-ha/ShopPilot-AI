"""Unit tests for the Model Router."""

from collections.abc import Callable
from decimal import Decimal

import pytest

from backend.services.model_router.providers.base import (
    ChatResult,
    Message,
    ProviderError,
    ProviderRateLimitError,
    ProviderUnavailableError,
)
from backend.services.model_router.providers.fake import FakeProvider
from backend.services.model_router.registry import ModelConfig, ModelSpec
from backend.services.model_router.router import ModelRouter


def _factory_for(providers: dict[str, FakeProvider]) -> Callable[[str, ModelSpec], FakeProvider]:
    def factory(key: str, spec: ModelSpec) -> FakeProvider:
        return providers[key]

    return factory


def test_aliases_resolve_primary_then_fallback(model_config: ModelConfig) -> None:
    assert model_config.resolve("fast") == ["p/primary", "p/backup"]
    assert model_config.resolve("solo") == ["p/primary"]


def test_unknown_alias_raises(model_config: ModelConfig) -> None:
    with pytest.raises(KeyError):
        model_config.resolve("nope")


async def test_chat_uses_primary_and_records_usage(
    model_config: ModelConfig, user_message: list[Message]
) -> None:
    recorded: list[tuple[str, str]] = []
    primary = FakeProvider(model_name="primary", reply="from primary")
    router = ModelRouter(
        model_config,
        provider_factory=_factory_for({"p/primary": primary, "p/backup": FakeProvider()}),
        usage_recorder=lambda result, agent: recorded.append((result.content, agent)),
    )

    result = await router.chat("fast", user_message, agent_name="analytics")

    assert result.content == "from primary"
    assert recorded == [("from primary", "analytics")]
    # FakeProvider usage: 10 prompt * 2 / 1M + 5 completion * 8 / 1M
    assert result.cost_amount == Decimal("0.00006")


async def test_chat_falls_back_when_primary_fails(
    model_config: ModelConfig, user_message: list[Message]
) -> None:
    primary = FakeProvider(fail_times=10)  # always fails
    backup = FakeProvider(model_name="backup", reply="from backup")
    router = ModelRouter(
        model_config,
        provider_factory=_factory_for({"p/primary": primary, "p/backup": backup}),
    )

    result = await router.chat("fast", user_message)

    assert result.content == "from backup"


async def test_chat_raises_when_all_models_fail(
    model_config: ModelConfig, user_message: list[Message]
) -> None:
    router = ModelRouter(
        model_config,
        provider_factory=_factory_for(
            {"p/primary": FakeProvider(fail_times=10), "p/backup": FakeProvider(fail_times=10)}
        ),
    )

    with pytest.raises(ProviderError):
        await router.chat("fast", user_message)


async def test_retryable_errors_are_declared(
    model_config: ModelConfig, user_message: list[Message]
) -> None:
    # A provider raising a retryable error is retried before fallback.
    attempts = {"n": 0}

    class FlakyOnce(FakeProvider):
        async def chat(self, *args: object, **kwargs: object) -> ChatResult:
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise ProviderRateLimitError("429")
            return await super().chat(*args, **kwargs)  # type: ignore[arg-type]

    router = ModelRouter(
        model_config,
        provider_factory=_factory_for(
            {"p/primary": FlakyOnce(reply="ok after retry"), "p/backup": FakeProvider()}
        ),
    )

    result = await router.chat("fast", user_message)

    assert result.content == "ok after retry"
    assert attempts["n"] == 2


async def test_embed_uses_primary(model_config: ModelConfig) -> None:
    router = ModelRouter(
        model_config,
        provider_factory=_factory_for({"p/primary": FakeProvider(embedding_dim=4)}),
    )

    result = await router.embed("solo", ["a", "b"])

    assert len(result.embeddings) == 2
    assert len(result.embeddings[0]) == 4


async def test_capabilities_reported(model_config: ModelConfig) -> None:
    router = ModelRouter(model_config, provider_factory=_factory_for({"p/primary": FakeProvider()}))
    spec = router.capabilities("fast")
    assert spec.model == "primary"


def test_fake_provider_unavailable_error() -> None:
    # ProviderUnavailableError is a retryable ProviderError subclass.
    assert issubclass(ProviderUnavailableError, ProviderError)
