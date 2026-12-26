"""How many requests the API accepts in a minute, and where it counts them."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import PositiveInt

from khoailanggraph.shared.quantities.duration import Duration
from khoailanggraph.shared.settings.config_file import InFile
from khoailanggraph.shared.settings.env import EnvSettings


class RateLimitStoreKind(StrEnum):
    """Where the requests are counted."""

    # In the process, which must then be the only one that serves the API.
    MEMORY = "memory"
    # In the database, for all the processes that serve the API together.
    DATABASE = "database"


class RateLimitSettings(EnvSettings):
    """The limits after which the API answers 429 rate_limited."""

    rate_limit_store: RateLimitStoreKind = RateLimitStoreKind.MEMORY
    # What each of the limits below counts over.
    rate_limit_period: Annotated[Duration, InFile("rate_limits.period")]
    # Requests per user.
    rate_limit_max_requests: Annotated[PositiveInt, InFile("rate_limits.max_requests")]
    # The ones among them that start work of a model or let it go on.
    rate_limit_max_run_requests: Annotated[PositiveInt, InFile("rate_limits.max_run_requests")]
    # Attempts per IP address on login and registration.
    rate_limit_max_auth_attempts: Annotated[PositiveInt, InFile("rate_limits.max_auth_attempts")]
    # Attempts to sign in to one account, from all addresses together.
    rate_limit_max_login_attempts: Annotated[PositiveInt, InFile("rate_limits.max_login_attempts")]
