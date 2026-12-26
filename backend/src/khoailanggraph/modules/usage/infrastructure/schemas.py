"""The shapes of the usage of a user in a month."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class UsageTotalsSchema(BaseModel):
    """The tokens, cost and time that steps used."""

    model_config = ConfigDict(extra="forbid")

    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cost_usd: float
    duration_ms: int


class UsageGroupSchema(BaseModel):
    """The usage of one day, project, agent role or model of the month."""

    model_config = ConfigDict(extra="forbid")

    key: str
    usage: UsageTotalsSchema


class UsageResponse(BaseModel):
    """The usage of a user in one calendar month in UTC, with the budget of the month."""

    model_config = ConfigDict(extra="forbid")

    month: str
    budget_usd: float | None
    total: UsageTotalsSchema
    groups: list[UsageGroupSchema]


class BudgetBody(BaseModel):
    """The budget of a month that the user sets."""

    model_config = ConfigDict(extra="forbid")

    budget_usd: float | None = Field(
        ge=0,
        description="The budget of a month in US dollars; null removes it, so that the default of "
        "the server applies.",
    )


class BudgetResponse(BaseModel):
    """The budget that applies to the months of the user."""

    model_config = ConfigDict(extra="forbid")

    budget_usd: float | None = Field(
        description="The budget that applies: the one the user set, else the default of the "
        "server; null when there is no limit."
    )
