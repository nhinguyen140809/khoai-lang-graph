"""A value outside its list is found and settled by the model, never guessed."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, ValidationError

from khoailanggraph.shared.agents.closed_fields import ClosedField, NoneFits, open_values
from khoailanggraph.shared.agents.validation_issues import (
    GIVEN_LENGTH,
    ISSUES_SHOWN,
    InvalidOutputError,
    describe_issues,
    issues_of,
)
from khoailanggraph.shared.types.validation_issue import ValidationIssue
from khoailanggraph.shared.types.vocabulary import Vocabulary

COLORS = Vocabulary(("light green", "dark_red", "Blue."))


class Part(BaseModel):
    name: str
    color: str | None


class Car(BaseModel):
    parts: list[Part]
    extras: list[str] = []


def _car(*colors: str | None) -> Car:
    return Car(parts=[Part(name=str(at), color=color) for at, color in enumerate(colors)])


def _colors(car: Car) -> list[str | None]:
    return [part.color for part in car.parts]


@pytest.mark.parametrize(
    ("written", "same"),
    [
        ("light green", "light green"),
        ("  Light  GREEN. ", "light green"),
        ("Dark red", "dark_red"),
        ("blue", "Blue."),
        ("light green paint", None),
        ("green", None),
        ("", None),
    ],
)
def test_only_the_form_of_a_value_may_differ(written: str, same: str | None) -> None:
    assert COLORS.same_as(written) == same


def test_a_form_that_two_values_have_is_not_settled() -> None:
    assert Vocabulary(("a b", "A-B")).same_as("a_b") is None


def test_the_closest_values_are_spelled_as_the_list_spells_them() -> None:
    assert COLORS.closest_to("drak red") == ("dark_red",)
    assert COLORS.closest_to("zzz") == ()


def test_a_value_that_differs_in_form_is_rewritten_and_any_other_is_open() -> None:
    car = _car("Dark Red", "green-ish light", "blue")

    (wrong,) = open_values(car, [ClosedField("parts.color", COLORS)])

    assert _colors(car) == ["dark_red", "green-ish light", "Blue."]
    assert wrong.issue.path == "parts[1].color"
    assert "light green | dark_red | Blue." in wrong.issue.reason


def test_a_field_without_a_list_takes_every_value() -> None:
    assert open_values(_car("anything"), [ClosedField("parts.color", Vocabulary(()))]) == []


def test_an_empty_value_is_open_only_where_one_is_needed() -> None:
    optional = ClosedField("parts.color", COLORS, NoneFits.LEAVE_EMPTY)

    assert open_values(_car(None), [optional]) == []
    assert len(open_values(_car(None), [ClosedField("parts.color", COLORS)])) == 1


def test_a_choice_settles_a_value_only_when_it_is_allowed() -> None:
    car = _car("grass")
    (wrong,) = open_values(car, [ClosedField("parts.color", COLORS)])

    assert not wrong.settle("leaf")
    assert not wrong.settle(None), "this field offers no null"
    assert _colors(car) == ["grass"]
    assert wrong.settle("Light green")
    assert _colors(car) == ["light green"]


def test_what_becomes_of_a_value_for_which_nothing_fits() -> None:
    empty, dropped = _car("x", "blue"), _car("x", "blue", "x")
    for value in open_values(empty, [ClosedField("parts.color", COLORS, NoneFits.LEAVE_EMPTY)]):
        assert value.settle(None)
    for value in open_values(dropped, [ClosedField("parts.color", COLORS, NoneFits.DROP_ENTRY)]):
        value.give_up()

    assert _colors(empty) == [None, "Blue."]
    assert _colors(dropped) == ["Blue."]


def test_entries_of_a_list_of_texts_keep_their_place_when_one_is_left_out() -> None:
    car = Car(parts=[], extras=["nothing", "blue", "grass"])
    first, second = open_values(car, [ClosedField("extras", COLORS, NoneFits.DROP_ENTRY)])

    assert first.settle(None)
    assert second.settle("light green")
    assert car.extras == ["Blue.", "light green"]


def test_giving_up_refuses_the_answer_or_keeps_the_last_resort() -> None:
    car = _car("grass")
    (wrong,) = open_values(car, [ClosedField("parts.color", COLORS)])
    with pytest.raises(InvalidOutputError, match=r"parts\[0\].color"):
        wrong.give_up()

    (wrong,) = open_values(car, [ClosedField("parts.color", COLORS, last_resort="dark_red")])
    wrong.give_up()
    assert _colors(car) == ["dark_red"]


def test_the_message_names_the_place_the_value_and_the_closest_one() -> None:
    text = describe_issues([ValidationIssue("Not allowed", "a[0].b", "blu", "blue")])

    assert text == "1. `a[0].b`: Not allowed. You gave: 'blu'. The closest one is 'blue'."


def test_the_message_stays_short_for_a_broken_answer() -> None:
    text = describe_issues([ValidationIssue("Wrong", "a", "x" * 400_000)] * (ISSUES_SHOWN + 5))

    assert len(text) < (GIVEN_LENGTH + 100) * ISSUES_SHOWN
    assert text.endswith("... and 5 more.")


def test_the_errors_of_a_schema_name_the_field() -> None:
    with pytest.raises(ValidationError) as refused:
        Car.model_validate({"parts": [{"name": ["a"], "other": 1}]})

    wrong, missing = issues_of(refused.value)
    assert (wrong.path, wrong.given) == ("parts[0].name", "['a']")
    assert (missing.path, missing.given) == ("parts[0].color", None)
