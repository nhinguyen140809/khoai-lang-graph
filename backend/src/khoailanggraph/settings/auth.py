"""Accounts and their sessions: the cookie and how often the last use of a session is written."""

from __future__ import annotations

from pydantic import PositiveInt  # noqa: TC002 - pydantic reads the annotation at run time

from khoailanggraph.settings.env import EnvSettings


class AuthSettings(EnvSettings):
    """How users sign in and how their sessions are kept."""

    # The session cookie is HTTPS-only when true. False keeps plain `http://localhost` working in
    # development; a deployment behind TLS sets SESSION_COOKIE_SECURE=true.
    session_cookie_secure: bool = False
    # How often the last use of a session is written, in seconds: a request within this time of
    # the last write leaves the session row as it is.
    session_touch_seconds: PositiveInt = 300
    # How long a session lasts after sign-in, in days.
    session_days: PositiveInt = 30
    # The fewest characters of a new password that a user sets.
    min_password_length: PositiveInt = 8
