"""The bounded decision layer that answers the gates of the workflow."""

from __future__ import annotations

from enum import StrEnum

from khoailanggraph.settings.env import EnvSettings

# Values that also mean the layer is off.
_OFF_WORDS = frozenset({"", "none"})


class DecisionProvider(StrEnum):
    """Who answers the gates: nobody, a mock, a model of the gateway, or the jev service."""

    OFF = "off"
    MOCK = "mock"
    LLM = "llm"
    JEV = "jev"

    @classmethod
    def _missing_(cls, value: object) -> DecisionProvider | None:
        word = str(value).strip().lower()
        return cls.OFF if word in _OFF_WORDS else cls.__members__.get(word.upper())


class DecisionFallback(StrEnum):
    """What answers when the provider fails: the mock, or nothing."""

    MOCK = "mock"
    OFF = "off"

    @classmethod
    def _missing_(cls, value: object) -> DecisionFallback | None:
        word = str(value).strip().lower()
        return cls.OFF if word in _OFF_WORDS else cls.__members__.get(word.upper())


class DecisionSettings(EnvSettings):
    """The provider of the decision layer and the confidence it acts on."""

    # "off" keeps every gate on the value of the model, "mock" confirms the defaults, "llm" asks
    # a model of the gateway, "jev" answers through typesafe_sdk (the `jev` dependency group).
    decision_provider: DecisionProvider = DecisionProvider.OFF
    decision_fallback: DecisionFallback = DecisionFallback.MOCK
    # The model the llm provider asks; None keeps the default of the model profiles.
    decision_model: str | None = None
    decision_auto_confidence: float | None = None
    decision_review_confidence: float | None = None
    # The credentials of the jev provider; the SDK also reads the variables of the same names.
    typesafe_api_key: str | None = None
    typesafe_base_url: str | None = None
