#!/usr/bin/env python
"""Write the published prices of the models in `config/` to `config/model_prices.json`.

The models are those that a `config/models*.yaml` names with `priced_as`; the prices and context
windows come from the price list that LiteLLM keeps for every provider:

    uv run python scripts/sync_model_prices.py          # write the file
    uv run python scripts/sync_model_prices.py --check  # list what changed, exit 1

The file is committed, so the app reads no price over the network and a change of price is
reviewed like any other change.
"""

from __future__ import annotations

import argparse
import sys

import httpx
from yaml import safe_load

from khoailanggraph.modules.model_access.infrastructure.registry_file import (
    PublishedFacts,
    PublishedPrices,
)
from khoailanggraph.shared.settings import BACKEND_DIR

PRICES_URL = (
    "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
)
CONFIG_DIR = BACKEND_DIR / "config"
PRICES_FILE = CONFIG_DIR / "model_prices.json"
TOKENS_PER_PRICE = 1_000_000
REQUEST_TIMEOUT_SECONDS = 30.0


def priced_models() -> list[str]:
    """Every `priced_as` of the model configs, sorted."""
    return sorted(
        {
            name
            for file in CONFIG_DIR.glob("models*.yaml")
            for entry in safe_load(file.read_text(encoding="utf-8")).get("allowlist", [])
            if (name := entry.get("priced_as"))
        }
    )


def facts_of(name: str, listed: dict[str, dict[str, float]]) -> PublishedFacts:
    """The facts of one model of the list. A model without a window, an input price or an output
    price is an error, since a missing price would count as free."""
    entry = listed.get(name)
    if entry is None:
        msg = f"{name}: not in the price list"
        raise ValueError(msg)

    def price(field: str) -> float | None:
        # The list writes 0 for a price that a provider does not have.
        value = entry.get(field)
        return round(value * TOKENS_PER_PRICE, 6) if value else None

    facts = PublishedFacts(
        context_window=int(entry.get("max_input_tokens") or 0),
        input_price_per_mtok=price("input_cost_per_token"),
        output_price_per_mtok=price("output_cost_per_token"),
        cache_read_price_per_mtok=price("cache_read_input_token_cost"),
        cache_write_price_per_mtok=price("cache_creation_input_token_cost"),
    )
    if not (facts.context_window and facts.input_price_per_mtok and facts.output_price_per_mtok):
        msg = f"{name}: the price list has no context window, input price or output price"
        raise ValueError(msg)
    return facts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="write nothing; exit 1 on a change")
    check = parser.parse_args().check

    listed = httpx.get(PRICES_URL, timeout=REQUEST_TIMEOUT_SECONDS).raise_for_status().json()
    latest = PublishedPrices(
        source=PRICES_URL, models={name: facts_of(name, listed) for name in priced_models()}
    )
    current = (
        PublishedPrices.model_validate_json(PRICES_FILE.read_text(encoding="utf-8")).models
        if PRICES_FILE.exists()
        else {}
    )
    changed = sorted(
        name
        for name in current.keys() | latest.models.keys()
        if current.get(name) != latest.models.get(name)
    )
    for name in changed:
        print(f"{name}: {current.get(name)} -> {latest.models.get(name)}")
    if not changed:
        print("The prices are up to date.")
    elif not check:
        PRICES_FILE.write_text(latest.model_dump_json(indent=2, exclude_none=True) + "\n", "utf-8")
    return 1 if check and changed else 0


if __name__ == "__main__":
    sys.exit(main())
