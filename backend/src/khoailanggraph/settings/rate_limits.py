"""How many requests the API accepts in a minute."""

from __future__ import annotations

from typing import Annotated

from khoailanggraph.settings.config_file import InFile
from khoailanggraph.settings.env import EnvSettings


class RateLimitSettings(EnvSettings):
    """The limits after which the API answers 429 rate_limited."""

    # Requests per minute and per user.
    requests_per_minute: Annotated[int, InFile("rate_limits.requests_per_minute")]
    # Attempts per minute and per IP address on login and registration.
    auth_attempts_per_minute: Annotated[int, InFile("rate_limits.auth_attempts_per_minute")]
