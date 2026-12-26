"""The router of version 1 of the API: every feature router mounts under here.

The guards are declared once for a group of routes, not on each route. Every state-changing route
checks the origin. The routes that open and close a session are open to everyone; every other route
is open only to a signed-in user, so a new route is guarded unless it is added to the open group.

A path that no route serves responds 401 without a session and 404 with one, so nobody learns from
the response which ids exist. Its router is mounted after the version router and outside its guards,
so the origin check never responds for it first.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, Request

from khoailanggraph.api import messages
from khoailanggraph.api.rate_limit import RequestOfUserLimit
from khoailanggraph.api.versions import V1_PREFIX
from khoailanggraph.modules.accounts.infrastructure.auth.router import router as auth_router
from khoailanggraph.modules.accounts.infrastructure.profile.router import router as profile_router
from khoailanggraph.modules.accounts.infrastructure.security.router import router as security_router
from khoailanggraph.modules.accounts.infrastructure.user_settings.router import (
    router as settings_router,
)
from khoailanggraph.modules.artifacts.infrastructure.api.router import router as artifacts_router
from khoailanggraph.modules.documents.infrastructure.api.router import router as documents_router
from khoailanggraph.modules.execution.infrastructure.message_api.message_router import (
    router as message_router,
)
from khoailanggraph.modules.exports.infrastructure.api.router import router as exports_router
from khoailanggraph.modules.model_catalog.infrastructure.router import (
    router as model_catalog_router,
)
from khoailanggraph.modules.projects.infrastructure.router import router as projects_router
from khoailanggraph.modules.runs.infrastructure.api.router import router as runs_router
from khoailanggraph.modules.threads.infrastructure.api.router import router as threads_router
from khoailanggraph.modules.trace_links.infrastructure.router import router as trace_links_router
from khoailanggraph.modules.usage.adapters import usage_router
from khoailanggraph.modules.workflow.infrastructure.router import router as workflow_router
from khoailanggraph.shared.http.deps import OriginCheck
from khoailanggraph.shared.http.session.current_user import SignedIn
from khoailanggraph.shared.http.state.request_state import signed_in_user_of
from khoailanggraph.shared.types.errors import not_found, unauthenticated

if TYPE_CHECKING:
    from fastapi.routing import APIRoute


def operation_id(route: APIRoute) -> str:
    """The id of an operation in the schema: its tag and the name of its function. It stays the
    same when the path changes, and a client generated from the schema names its call after it."""
    return "_".join([*(str(tag) for tag in route.tags[:1]), route.name])


v1_router = APIRouter(
    prefix=V1_PREFIX,
    dependencies=[OriginCheck],
    generate_unique_id_function=operation_id,
)
v1_router.include_router(auth_router)

signed_in_router = APIRouter(dependencies=[SignedIn, RequestOfUserLimit])
signed_in_router.include_router(profile_router)
signed_in_router.include_router(security_router)
signed_in_router.include_router(settings_router)
signed_in_router.include_router(usage_router)
signed_in_router.include_router(projects_router)
signed_in_router.include_router(threads_router)
signed_in_router.include_router(model_catalog_router)
signed_in_router.include_router(message_router)
signed_in_router.include_router(runs_router)
signed_in_router.include_router(artifacts_router)
signed_in_router.include_router(trace_links_router)
signed_in_router.include_router(workflow_router)
signed_in_router.include_router(documents_router)
signed_in_router.include_router(exports_router)
v1_router.include_router(signed_in_router)


unmatched_router = APIRouter(prefix=V1_PREFIX)


@unmatched_router.api_route(
    "/{rest:path}",
    methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    include_in_schema=False,
)
async def require_session(rest: str, request: Request) -> None:  # noqa: ARG001, RUF029 - older than the rule
    """The response to a path that no route serves: 401 without a session, 404 with one."""
    if signed_in_user_of(request) is None:
        raise unauthenticated()
    raise not_found(messages.PAGE_NOT_FOUND)
