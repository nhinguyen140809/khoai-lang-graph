"""What the tokens of a call cost at the prices of its model."""

from __future__ import annotations

import pytest

from khoailanggraph.modules.model_access import cost_of
from khoailanggraph.modules.model_access.domain.model_registry import ModelFacts
from khoailanggraph.modules.usage import UsageTotals

MILLION = 1_000_000
USED = UsageTotals(
    input_tokens=MILLION,
    cache_read_tokens=MILLION,
    cache_write_tokens=MILLION,
    output_tokens=MILLION,
)


@pytest.mark.parametrize(
    ("prices", "cost"),
    [
        (
            ModelFacts(
                context_window=1000,
                input_price_per_mtok=2,
                output_price_per_mtok=8,
                cache_read_price_per_mtok=0.5,
                cache_write_price_per_mtok=3,
            ),
            13.5,
        ),
        (ModelFacts(context_window=1000, input_price_per_mtok=2, output_price_per_mtok=8), 14),
        (ModelFacts(context_window=1000), 0),
        (None, 0),
    ],
    ids=["every price", "cached tokens cost as input", "no price", "a model that is not listed"],
)
def test_the_tokens_cost_what_the_model_asks_for_them(
    prices: ModelFacts | None, cost: float
) -> None:
    assert cost_of(prices, USED) == cost
