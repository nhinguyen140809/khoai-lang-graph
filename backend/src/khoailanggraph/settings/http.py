"""The HTTP interface: origins, cookies, request limits, interactive docs and error types."""

from __future__ import annotations

from pydantic import PositiveInt  # noqa: TC002 - pydantic reads the annotation at run time

from khoailanggraph.settings.env import EnvSettings


class HttpSettings(EnvSettings):
    """How the API answers requests."""

    # Origins the CSRF check accepts besides the request host. In development the web app is
    # served on :3000 and proxies /api, so its origin is accepted; a deployment sets its own list.
    csrf_allowed_origins: tuple[str, ...] = ("http://localhost:3000",)
    # The session cookie is HTTPS-only when true. False keeps plain `http://localhost` working in
    # development; a deployment behind TLS sets SESSION_COOKIE_SECURE=true.
    session_cookie_secure: bool = False
    # How often the last use of a session is written, in seconds: a request within this time of
    # the last write leaves the session row as it is.
    session_touch_seconds: PositiveInt = 300
    # Requests per minute and per user that the API accepts (429 rate_limited after that).
    requests_per_minute: int = 1200
    # Attempts per minute and per IP address on login and registration.
    auth_attempts_per_minute: int = 20
    # The interactive API docs (/docs, /redoc, /openapi.json). None serves them outside
    # `production` only; API_DOCS_ENABLED=true|false sets the rule explicitly.
    api_docs_enabled: bool | None = None
    # The start of the `type` URI of an error answer: the type of an error is this value followed
    # by its code. Unset, every error answer has the type `about:blank` and is told apart by its
    # `code` only.
    problem_type_base_url: str | None = None
