"""OpenAI-compatible provider base (Qwen, DeepSeek, GLM, Doubao)."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

import httpx

from backend.services.model_router.providers.base import (
    BaseProvider,
    ChatResult,
    EmbeddingResult,
    Message,
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    ToolCall,
    ToolSpec,
    Usage,
)


class OpenAICompatibleProvider(BaseProvider):
    """Talks to any vendor exposing the OpenAI chat/completions protocol."""

    def __init__(
        self,
        *,
        provider_name: str,
        model_name: str,
        base_url: str,
        api_key: str,
        timeout_seconds: float = 60.0,
        price_per_1m_input: Decimal = Decimal("0"),
        price_per_1m_output: Decimal = Decimal("0"),
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.provider_name = provider_name
        self.model_name = model_name
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout_seconds
        self._price_in = price_per_1m_input
        self._price_out = price_per_1m_output
        self._client = client

    # ------------------------------------------------------------------ http
    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        owns_client = self._client is None
        client = self._client or httpx.AsyncClient(timeout=self._timeout)
        try:
            response = await client.post(
                f"{self._base_url}{path}", json=payload, headers=self._headers()
            )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(f"{self.provider_name} timed out") from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(f"{self.provider_name} unreachable: {exc}") from exc
        finally:
            if owns_client:
                await client.aclose()

        if response.status_code in (401, 403):
            raise ProviderAuthError(f"{self.provider_name} rejected credentials")
        if response.status_code == 429:
            raise ProviderRateLimitError(f"{self.provider_name} rate limited")
        if response.status_code >= 500:
            raise ProviderUnavailableError(f"{self.provider_name} returned {response.status_code}")
        if response.status_code >= 400:
            raise ProviderError(
                f"{self.provider_name} error {response.status_code}: {response.text[:300]}"
            )
        data: dict[str, Any] = response.json()
        return data

    # ------------------------------------------------------------------ cost
    def _cost(self, usage: Usage) -> Decimal:
        return (
            Decimal(usage.prompt_tokens) * self._price_in
            + Decimal(usage.completion_tokens) * self._price_out
        ) / Decimal(1_000_000)

    # ------------------------------------------------------------------ chat
    async def chat(
        self,
        messages: list[Message],
        *,
        tools: list[ToolSpec] | None = None,
        response_format: dict[str, Any] | None = None,
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> ChatResult:
        payload: dict[str, Any] = {
            "model": self.model_name,
            "messages": [m.model_dump(exclude_none=True) for m in messages],
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                }
                for t in tools
            ]
        if response_format:
            payload["response_format"] = response_format
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        started = time.perf_counter()
        data = await self._post("/chat/completions", payload)
        latency_ms = int((time.perf_counter() - started) * 1000)

        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        tool_calls = [
            ToolCall(
                id=tc.get("id", ""),
                name=(tc.get("function") or {}).get("name", ""),
                arguments=_parse_arguments((tc.get("function") or {}).get("arguments")),
            )
            for tc in message.get("tool_calls") or []
        ]
        raw_usage = data.get("usage") or {}
        usage = Usage(
            prompt_tokens=raw_usage.get("prompt_tokens", 0),
            completion_tokens=raw_usage.get("completion_tokens", 0),
            total_tokens=raw_usage.get("total_tokens", 0),
        )
        return ChatResult(
            content=message.get("content") or "",
            tool_calls=tool_calls,
            usage=usage,
            provider=self.provider_name,
            model=self.model_name,
            latency_ms=latency_ms,
            cost_amount=self._cost(usage),
        )

    # --------------------------------------------------------------- embed
    async def embed(self, texts: list[str]) -> EmbeddingResult:
        payload = {"model": self.model_name, "input": texts}
        data = await self._post("/embeddings", payload)
        raw_usage = data.get("usage") or {}
        return EmbeddingResult(
            embeddings=[item["embedding"] for item in data.get("data", [])],
            usage=Usage(
                prompt_tokens=raw_usage.get("prompt_tokens", 0),
                total_tokens=raw_usage.get("total_tokens", 0),
            ),
            provider=self.provider_name,
            model=self.model_name,
        )


def _parse_arguments(raw: Any) -> dict[str, Any]:
    import json

    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}
