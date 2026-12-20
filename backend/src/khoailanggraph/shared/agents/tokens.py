"""How many tokens a text takes, estimated before the model is called.

The provider counts the tokens exactly, but only after a call. A budget needs the number before it,
so it is estimated from the length of the text.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class TokenEstimator:
    """Estimates with the average number of characters that one token of a model holds. A lower
    number gives a higher estimate, so a budget is kept even for a language with short tokens."""

    chars_per_token: float

    def __post_init__(self) -> None:
        if self.chars_per_token <= 0:
            msg = "a token holds more than 0 characters"
            raise ValueError(msg)

    def tokens_in(self, text: str) -> int:
        """The tokens of a text, rounded up."""
        return math.ceil(len(text) / self.chars_per_token)

    def chars_in(self, tokens: int) -> int:
        """The longest text, in characters, that is estimated at no more than `tokens`."""
        return math.floor(tokens * self.chars_per_token)
