"""How many requests the API accepts in a minute."""

from __future__ import annotations

from khoailanggraph.settings.env import EnvSettings


class RateLimitSettings(EnvSettings):
    """The limits after which the API answers 429 rate_limited."""

    # Requests per minute and per user.
    requests_per_minute: int = 1200
    # Attempts per minute and per IP address on login and registration.
    auth_attempts_per_minute: int = 20
