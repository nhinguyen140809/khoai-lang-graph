"""The schema of the API, with the errors that each operation responds with.

FastAPI writes the responses that a route returns. The errors come from the guards that the route
and its routers depend on and from the route itself, each of which declares its own
(`platform.http.guard_errors`), and from the validation of its parameters and its body. Every error
has the body of a `Problem`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute

from khoailanggraph.api.error_statuses import HTTP_STATUSES
from khoailanggraph.api.errors import Problem
from khoailanggraph.shared.http.responses.guard_errors import errors_of
from khoailanggraph.shared.types.errors import ERRORS, ErrorCode
from khoailanggraph.shared.types.media_types import MediaType

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from fastapi.dependencies.models import Dependant

COMPONENTS_REF = "#/components/schemas/{model}"
PROBLEM_REF = COMPONENTS_REF.format(model=Problem.__name__)
# What FastAPI writes for a refused request when nothing else is said; replaced by `Problem`.
FASTAPI_VALIDATION_SCHEMAS = ("HTTPValidationError", "ValidationError")
FASTAPI_VALIDATION_REFS = tuple(
    COMPONENTS_REF.format(model=name) for name in FASTAPI_VALIDATION_SCHEMAS
)
# The parts of an operation that a request fills.
REQUEST_BODY = "requestBody"
PARAMETERS = "parameters"
# A parameter whose schema says only this much takes any text: no value of it is refused.
STRING_SCHEMA = {"type": "string"}
ANNOTATION_KEYS = ("title", "description")
NULL_TYPE = "null"


class ErrorDocumentingApp(FastAPI):
    """The application, whose schema lists the errors of each operation."""

    def openapi(self) -> dict[str, object]:
        """The schema of FastAPI, with the errors added each time FastAPI builds it again."""
        before = self.openapi_schema
        schema = super().openapi()
        if schema is not before:
            add_errors(schema, self.routes)
        return schema


def add_errors(schema: dict[str, object], routes: Iterable[object]) -> None:
    """Write into the schema the errors of every operation of these routes."""
    paths = _mapping(schema.get("paths"))
    for path, route, router_calls in _routes_with_guards(routes, "", frozenset()):
        operations = _mapping(paths.get(path))
        calls = router_calls | _reached_calls(route.dependant)
        for method in route.methods or ():
            operation = _mapping(operations.get(method.lower()))
            if not operation:
                continue
            codes = errors_of(calls, method)
            if _can_refuse(operation):
                codes.add(ErrorCode.VALIDATION_FAILED)
            responses = _mapping(operation.get("responses"))
            _drop_fastapi_errors(responses)
            responses.update(_problem_responses(codes))
    _add_problem(_mapping(_mapping(schema.get("components")).get("schemas")), schema)


def _can_refuse(operation: dict[str, object]) -> bool:
    """Whether the validation of the request can refuse it: it has a body, or a parameter that is
    required or that takes less than any text."""
    if REQUEST_BODY in operation:
        return True
    parameters = operation.get(PARAMETERS)
    return isinstance(parameters, list) and any(
        _refusable_parameter(_mapping(parameter)) for parameter in parameters
    )


def _refusable_parameter(parameter: dict[str, object]) -> bool:
    """Whether a value of this parameter can be refused."""
    if parameter.get("required") is True:
        return True
    schema = _mapping(parameter.get("schema"))
    options = schema.get("anyOf", [schema])
    if not isinstance(options, list):
        return True
    for option in map(_mapping, options):
        shape = {key: value for key, value in option.items() if key not in ANNOTATION_KEYS}
        if shape not in (STRING_SCHEMA, {"type": NULL_TYPE}):
            return True
    return False


def _drop_fastapi_errors(responses: dict[str, object]) -> None:
    """Drop the response that FastAPI writes for a refused request; `Problem` replaces it."""
    for status, response in list(responses.items()):
        if any(ref in repr(response) for ref in FASTAPI_VALIDATION_REFS):
            del responses[status]


def _routes_with_guards(
    routes: Iterable[object], prefix: str, calls: frozenset[object]
) -> Iterator[tuple[str, APIRoute, frozenset[object]]]:
    """Each route with its full path and the dependencies of the routers above it."""
    for route in routes:
        if isinstance(route, APIRoute):
            if route.include_in_schema:
                yield prefix + route.path, route, calls
        elif isinstance(router := getattr(route, "original_router", None), APIRouter):
            below = calls | {depends.dependency for depends in router.dependencies}
            yield from _routes_with_guards(router.routes, prefix + router.prefix, below)


def _reached_calls(dependant: Dependant) -> frozenset[object]:
    """The route and every dependency it reaches."""
    found: set[object] = {dependant.call}
    for dependency in dependant.dependencies:
        found |= _reached_calls(dependency)
    return frozenset(found)


def _problem_responses(codes: Iterable[ErrorCode]) -> dict[str, object]:
    """The responses of these errors, one for each status, named by the titles of its codes."""
    titles: dict[int, list[str]] = {}
    for code in codes:
        status = HTTP_STATUSES.get(code)
        if status is not None:
            titles.setdefault(status, []).append(ERRORS[code].title)
    return {
        str(status): {
            "description": ", ".join(sorted(names)),
            "content": {MediaType.PROBLEM_JSON: {"schema": {"$ref": PROBLEM_REF}}},
        }
        for status, names in sorted(titles.items())
    }


def _add_problem(components: dict[str, object], schema: dict[str, object]) -> None:
    """Add the schema of `Problem` and drop the error shapes of FastAPI that no response uses."""
    problem = Problem.model_json_schema(ref_template=COMPONENTS_REF)
    nested = _mapping(problem.pop("$defs", None))
    for name, definition in nested.items():
        components.setdefault(name, definition)
    components[Problem.__name__] = problem
    paths = repr(schema.get("paths"))
    for name, ref in zip(FASTAPI_VALIDATION_SCHEMAS, FASTAPI_VALIDATION_REFS, strict=True):
        if ref not in paths:
            components.pop(name, None)


def _mapping(value: object) -> dict[str, object]:
    """A part of the schema that is an object; an empty one when it is missing."""
    if isinstance(value, dict):
        return value
    return {}
