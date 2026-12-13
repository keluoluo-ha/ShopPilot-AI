"""Cost estimation helpers (decimal arithmetic, never float)."""

from decimal import Decimal

from backend.services.model_router.registry import ModelSpec


def estimate_cost(spec: ModelSpec, prompt_tokens: int, completion_tokens: int) -> Decimal:
    price_in = Decimal(str(spec.price_per_1m_input))
    price_out = Decimal(str(spec.price_per_1m_output))
    return (Decimal(prompt_tokens) * price_in + Decimal(completion_tokens) * price_out) / Decimal(
        1_000_000
    )
