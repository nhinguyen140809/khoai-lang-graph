"""How many requests the API accepts in a minute, and where it counts them."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import PositiveInt

from khoailanggraph.settings.config_file import InFile
from khoailanggraph.settings.env import EnvSettings


class RateLimitStoreKind(StrEnum):
    """Where the requests are counted."""

    # In the process, which must then be the only one that serves the API.
    MEMORY = "memory"
    # In the database, for all the processes that serve the API together.
    DATABASE = "database"


class RateLimitSettings(EnvSettings):
    """The limits after which the API answers 429 rate_limited."""

    rate_limit_store: RateLimitStoreKind = RateLimitStoreKind.MEMORY
    # Requests per minute and per user.
    requests_per_minute: Annotated[PositiveInt, InFile("rate_limits.requests_per_minute")]
    # The ones among them that start work of a model or let it go on.
    run_requests_per_minute: Annotated[PositiveInt, InFile("rate_limits.run_requests_per_minute")]
    # Attempts per minute and per IP address on login and registration.
    auth_attempts_per_minute: Annotated[PositiveInt, InFile("rate_limits.auth_attempts_per_minute")]
    # Attempts per minute to sign in to one account, from all addresses together.
    login_attempts_per_minute: Annotated[
        PositiveInt, InFile("rate_limits.login_attempts_per_minute")
    ]
