"""Hooks that add up what the calls of one piece of work used, for a caller that records the sum
once the work is done."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.model_access.application.client import ModelCallHooks
from khoailanggraph.modules.usage import UsageTotals

if TYPE_CHECKING:
    from khoailanggraph.shared.types.model_id import ModelId


class SummingCallHooks(ModelCallHooks):
    """Adds up what the calls used. No call is refused: the caller checks the budget before the
    work starts."""

    def __init__(self) -> None:
        self.usage = UsageTotals()

    def before_call(self) -> None:
        """Every call is allowed."""

    def on_text(self, text: str) -> None:
        """Nobody watches the text while it is written."""

    def after_call(self, model_id: ModelId, usage: UsageTotals) -> None:  # noqa: ARG002 - the shape of the hooks
        """Add the call to the sum."""
        self.usage = self.usage.plus(usage)
