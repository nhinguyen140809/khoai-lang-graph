"""Accounts and their sessions: the cookie and how often the last use of a session is written."""

from __future__ import annotations

from typing import Annotated

from pydantic import PositiveInt  # noqa: TC002 - pydantic reads the annotation at run time

from khoailanggraph.settings.config_file import InFile
from khoailanggraph.settings.env import EnvSettings
from khoailanggraph.shared.types.duration import Duration  # noqa: TC001 - pydantic reads the annotation at run time


class AuthSettings(EnvSettings):
    """How users sign in and how their sessions are kept."""

    # The session cookie is HTTPS-only when true. False keeps plain `http://localhost` working in
    # development; a deployment behind TLS sets SESSION_COOKIE_SECURE=true.
    session_cookie_secure: bool = False
    # How often the last use of a session is written: a request within this time of
    # the last write leaves the session row as it is.
    session_last_seen_interval: Annotated[Duration, InFile("auth.session.last_seen_interval")]
    # How long a session lasts after sign-in.
    session_lifetime: Annotated[Duration, InFile("auth.session.lifetime")]
    # The fewest characters of a new password that a user sets.
    min_password_length: Annotated[PositiveInt, InFile("auth.min_password_length")]
