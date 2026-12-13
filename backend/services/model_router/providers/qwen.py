"""Qwen (Alibaba DashScope, OpenAI-compatible mode)."""

from decimal import Decimal

from backend.services.model_router.providers.openai_compatible import (
    OpenAICompatibleProvider,
)


class QwenProvider(OpenAICompatibleProvider):
    def __init__(
        self,
        *,
        model_name: str,
        base_url: str,
        api_key: str,
        price_per_1m_input: Decimal = Decimal("0"),
        price_per_1m_output: Decimal = Decimal("0"),
    ) -> None:
        super().__init__(
            provider_name="qwen",
            model_name=model_name,
            base_url=base_url,
            api_key=api_key,
            price_per_1m_input=price_per_1m_input,
            price_per_1m_output=price_per_1m_output,
        )
