"""Model Router: alias resolution, retry, fallback and usage records."""

from __future__ import annotations

import os
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

import structlog
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from backend.core.config import get_settings
from backend.services.model_router.pricing import estimate_cost
from backend.services.model_router.providers.base import (
    BaseProvider,
    ChatResult,
    Message,
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    ToolSpec,
)
from backend.services.model_router.providers.deepseek import DeepSeekProvider
from backend.services.model_router.registry import ModelConfig, ModelSpec

logger = structlog.get_logger(__name__)

RETRYABLE = (ProviderRateLimitError, ProviderTimeoutError, ProviderUnavailableError)

UsageRecorder = Callable[[ChatResult, str], Any]


class ModelRouter:
    """Resolves logical aliases to providers and executes with fallback."""

    def __init__(
        self,
        config: ModelConfig,
        *,
        provider_factory: Callable[[str, ModelSpec], BaseProvider] | None = None,
        usage_recorder: UsageRecorder | None = None,
    ) -> None:
        self._config = config
        self._provider_factory = provider_factory or self._default_factory
        self._usage_recorder = usage_recorder
        self._providers: dict[str, BaseProvider] = {}

    @classmethod
    def from_yaml(
        cls,
        path: str | os.PathLike[str],
        *,
        provider_factory: Callable[[str, ModelSpec], BaseProvider] | None = None,
        usage_recorder: UsageRecorder | None = None,
    ) -> ModelRouter:
        return cls(
            ModelConfig.from_yaml(Path(path)),
            provider_factory=provider_factory,
            usage_recorder=usage_recorder,
        )

    # ------------------------------------------------------------- providers
    def _default_factory(self, key: str, spec: ModelSpec) -> BaseProvider:
        provider_spec = self._config.providers[spec.provider]
        # Read credentials from Settings (.env aware); fall back to the process env.
        settings = get_settings()
        base_url = (
            getattr(settings, provider_spec.base_url_env.lower(), "")
            or os.environ.get(provider_spec.base_url_env, "")
        )
        api_key = (
            getattr(settings, provider_spec.api_key_env.lower(), "")
            or os.environ.get(provider_spec.api_key_env, "")
        )
        common: dict[str, Any] = {
            "model_name": spec.model,
            "base_url": base_url,
            "api_key": api_key,
            "price_per_1m_input": Decimal(str(spec.price_per_1m_input)),
            "price_per_1m_output": Decimal(str(spec.price_per_1m_output)),
        }
        if spec.provider == "deepseek":
            return DeepSeekProvider(**common)
        raise ProviderError(f"No adapter for provider '{spec.provider}'")

    def _provider_for(self, key: str) -> BaseProvider:
        if key not in self._providers:
            self._providers[key] = self._provider_factory(key, self._config.model(key))
        return self._providers[key]

    # ------------------------------------------------------------------ chat
    async def chat(
        self,
        alias: str,
        messages: list[Message],
        *,
        tools: list[ToolSpec] | None = None,
        response_format: dict[str, Any] | None = None,
        temperature: float = 0.0,
        max_tokens: int | None = None,
        agent_name: str | None = None,
    ) -> ChatResult:
        candidates = self._config.resolve(alias)
        last_error: Exception | None = None

        for key in candidates:
            provider = self._provider_for(key)
            try:
                result = await self._call_with_retry(
                    provider,
                    messages,
                    tools=tools,
                    response_format=response_format,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
            except RETRYABLE as exc:
                last_error = exc
                logger.warning("model_fallback", alias=alias, model=key, error=str(exc))
                continue

            spec = self._config.model(key)
            if result.cost_amount == 0:
                result.cost_amount = estimate_cost(
                    spec, result.usage.prompt_tokens, result.usage.completion_tokens
                )
            logger.info(
                "flow_model_call",
                workflow_id=structlog.contextvars.get_contextvars().get("workflow_id"),
                agent=agent_name or "supervisor",
                alias=alias,
                model=key,
                tool_names=[spec.name for spec in tools] if tools else [],
                prompt_tokens=result.usage.prompt_tokens,
                completion_tokens=result.usage.completion_tokens,
                cost_amount=result.cost_amount,
            )
            if self._usage_recorder is not None:
                self._usage_recorder(result, agent_name or "")
            return result

        raise ProviderError(f"All models for alias '{alias}' failed: {last_error}")

    @retry(
        retry=retry_if_exception_type(RETRYABLE),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=0.5, max=8),
        reraise=True,
    )
    async def _call_with_retry(
        self, provider: BaseProvider, messages: list[Message], **kwargs: Any
    ) -> ChatResult:
        return await provider.chat(messages, **kwargs)

    # ------------------------------------------------------------------ misc
    def capabilities(self, alias: str) -> ModelSpec:
        return self._config.model(self._config.resolve(alias)[0])

    def available_aliases(self) -> dict[str, list[str]]:
        return {alias: self._config.resolve(alias) for alias in self._config.aliases}

    async def aclose(self) -> None:
        for provider in self._providers.values():
            await provider.aclose()
        self._providers.clear()
