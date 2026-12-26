"""The tokens, the cost and the time that calls of models used, added up."""

from __future__ import annotations

from dataclasses import dataclass

# A cost in US dollars is kept to the millionth, so that adding many small costs does not drift.
COST_DECIMALS = 6


@dataclass(frozen=True, slots=True, kw_only=True)
class UsageTotals:
    """What some calls of models used: their tokens, what they cost in US dollars and how long
    they took. The default is no use at all."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    duration_ms: int = 0

    def plus(self, other: UsageTotals) -> UsageTotals:
        """These totals with `other` added."""
        return UsageTotals(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cache_read_tokens=self.cache_read_tokens + other.cache_read_tokens,
            cache_write_tokens=self.cache_write_tokens + other.cache_write_tokens,
            cost_usd=round(self.cost_usd + other.cost_usd, COST_DECIMALS),
            duration_ms=self.duration_ms + other.duration_ms,
        )

    def minus(self, other: UsageTotals) -> UsageTotals:
        """These totals without `other`, which is a part of them."""
        return UsageTotals(
            input_tokens=self.input_tokens - other.input_tokens,
            output_tokens=self.output_tokens - other.output_tokens,
            cache_read_tokens=self.cache_read_tokens - other.cache_read_tokens,
            cache_write_tokens=self.cache_write_tokens - other.cache_write_tokens,
            cost_usd=round(self.cost_usd - other.cost_usd, COST_DECIMALS),
            duration_ms=self.duration_ms - other.duration_ms,
        )

    def is_zero(self) -> bool:
        """Whether no token, no cost and no time was used."""
        return self == UsageTotals()
