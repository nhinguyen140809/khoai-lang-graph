"""The HTTP interface: accepted origins, interactive docs and error types."""

from __future__ import annotations

from typing import Annotated

from khoailanggraph.shared.quantities.duration import Duration
from khoailanggraph.shared.settings.config_file import InFile
from khoailanggraph.shared.settings.env import EnvSettings


class HttpSettings(EnvSettings):
    """How the API answers requests."""

    # Origins the CSRF check accepts besides the request host. In development the web app is
    # served on :3000 and proxies /api, so its origin is accepted; a deployment sets its own list.
    csrf_allowed_origins: tuple[str, ...] = ("http://localhost:3000",)
    # The interactive API docs (/docs, /redoc, /openapi.json). None serves them outside
    # `production` only; API_DOCS_ENABLED=true|false sets the rule explicitly.
    api_docs_enabled: bool | None = None
    # The start of the `type` URI of an error answer: the type of an error is this value followed
    # by its code. Unset, every error answer has the type `about:blank` and is told apart by its
    # `code` only.
    problem_type_base_url: str | None = None
    # How long a repeated request with the same `Idempotency-Key` gets the first response back.
    idempotency_key_lifetime: Annotated[Duration, InFile("http.idempotency.key_lifetime")]
