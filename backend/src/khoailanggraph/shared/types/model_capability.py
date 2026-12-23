"""What a model can do beyond answering with text, as the models file lists it."""

from __future__ import annotations

from enum import StrEnum


class ModelCapability(StrEnum):
    """A feature that a model offers."""

    TOOL_CALLING = "tool_calling"
    STRUCTURED_OUTPUT = "structured_output"
    STREAMING = "streaming"
    VISION = "vision"
