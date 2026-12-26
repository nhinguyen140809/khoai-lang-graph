"""What the tokens of calls to a model cost, at the prices of the model.

The provider is the only source of token counts; the cost is computed here, from the prices of the
model in the registry, so no caller needs to know a price.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.usage import COST_DECIMALS

if TYPE_CHECKING:
    from khoailanggraph.modules.model_access.domain.model_registry import ModelFacts
    from khoailanggraph.modules.usage import UsageTotals

PER_MILLION = 1_000_000


def cost_of(prices: ModelFacts | None, usage: UsageTotals) -> float:
    """The cost in US dollars of the tokens of `usage` at `prices`, 0 without any. `input_tokens`
    is the input that was not read from or written to the cache. A price the provider does not
    publish counts as zero, and cached tokens that have no price of their own are charged as
    input."""
    if prices is None:
        return 0.0
    input_price = prices.input_price_per_mtok or 0.0
    read_price = (
        prices.cache_read_price_per_mtok
        if prices.cache_read_price_per_mtok is not None
        else input_price
    )
    write_price = (
        prices.cache_write_price_per_mtok
        if prices.cache_write_price_per_mtok is not None
        else input_price
    )
    total = (
        usage.input_tokens * input_price
        + usage.cache_read_tokens * read_price
        + usage.cache_write_tokens * write_price
        + usage.output_tokens * (prices.output_price_per_mtok or 0.0)
    )
    return round(total / PER_MILLION, COST_DECIMALS)
