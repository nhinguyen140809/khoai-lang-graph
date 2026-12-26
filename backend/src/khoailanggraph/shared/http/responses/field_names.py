"""The names that the API gives the fields of a request, put on the field problems of an operation.

An operation names a field by its name in the domain, such as `run_defaults`; the request names it
as the API does, such as `run_config`. A route runs the operation inside `api_field_names`, and the
problems that leave it name the fields of the request.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING

from khoailanggraph.shared.types.errors import AppError, FieldProblem

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping
    from enum import StrEnum

    from pydantic import BaseModel

# What separates the parts of the path of a field, as in `items.0.model_id`.
_PATH_SEPARATOR = "."


@contextmanager
def api_field_names(rename: Callable[[str], str]) -> Iterator[None]:
    """Run the block; an error with field problems leaves it with each field renamed by `rename`.
    Any other error leaves it as it came."""
    try:
        yield
    except AppError as error:
        if not error.errors:
            raise
        renamed = [
            FieldProblem(field=rename(problem["field"]), message=problem["message"])
            for problem in error.errors
        ]
        raise AppError(error.code, error.detail, renamed) from error


def given_fields[Field: StrEnum](
    request_body: BaseModel, fields: type[Field], api_names: Mapping[str, str] | None = None
) -> frozenset[Field]:
    """The members of `fields` that the request body sent. A member is named in the body by its
    name in `api_names`, or by its value when `api_names` leaves it out."""
    renames = api_names or {}
    field_of_api_name = {renames.get(field, field): field for field in fields}
    return frozenset(field_of_api_name[name] for name in request_body.model_fields_set)


def renamed_first_part(api_names: Mapping[str, str]) -> Callable[[str], str]:
    """A renaming that gives the first part of a path its name in `api_names`; a path whose first
    part is not there keeps its name."""

    def rename(path: str) -> str:
        first, separator, rest = path.partition(_PATH_SEPARATOR)
        return api_names.get(first, first) + separator + rest

    return rename


def nested_under(parent: str) -> Callable[[str], str]:
    """A renaming that puts every path under the field `parent` of the request."""

    def rename(path: str) -> str:
        return f"{parent}{_PATH_SEPARATOR}{path}"

    return rename
