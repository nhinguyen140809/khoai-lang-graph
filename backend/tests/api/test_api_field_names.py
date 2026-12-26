"""The field problems of an operation, renamed to the fields of the request."""

from __future__ import annotations

from enum import StrEnum

import pytest
from pydantic import BaseModel

from khoailanggraph.shared.http.responses.field_names import (
    api_field_names,
    given_fields,
    nested_under,
    renamed_first_part,
)
from khoailanggraph.shared.types.errors import AppError, ErrorCode, fields_invalid, not_found


class _BookField(StrEnum):
    TITLE = "title"
    RUN_DEFAULTS = "run_defaults"


class _BookPatch(BaseModel):
    title: str | None = None
    run_config: int | None = None


def test_the_fields_that_a_body_sent_are_given_by_their_names_in_the_domain() -> None:
    body = _BookPatch.model_validate({"title": None, "run_config": 3})

    given = given_fields(body, _BookField, {_BookField.RUN_DEFAULTS: "run_config"})

    assert given == {_BookField.TITLE, _BookField.RUN_DEFAULTS}


def test_a_field_that_a_body_left_out_is_not_given() -> None:
    assert given_fields(_BookPatch.model_validate({"title": "Plan"}), _BookField, {}) == {
        _BookField.TITLE
    }


def test_a_problem_leaves_with_the_name_of_the_request() -> None:
    rename = renamed_first_part({"run_defaults": "run_config"})

    with pytest.raises(AppError) as raised, api_field_names(rename):
        raise fields_invalid(
            [
                {"field": "run_defaults.max_steps", "message": "Too many."},
                {"field": "name", "message": "Empty."},
            ]
        )

    assert raised.value.code == ErrorCode.VALIDATION_FAILED
    assert raised.value.errors == [
        {"field": "run_config.max_steps", "message": "Too many."},
        {"field": "name", "message": "Empty."},
    ]


def test_a_problem_of_a_list_goes_under_the_field_of_the_list() -> None:
    with pytest.raises(AppError) as raised, api_field_names(nested_under("items")):
        raise fields_invalid([{"field": "0.model_id", "message": "Unknown."}])

    assert raised.value.errors == [{"field": "items.0.model_id", "message": "Unknown."}]


def test_an_error_without_field_problems_leaves_as_it_came() -> None:
    missing = not_found("No such thing.")

    with pytest.raises(AppError) as raised, api_field_names(nested_under("items")):
        raise missing

    assert raised.value is missing
