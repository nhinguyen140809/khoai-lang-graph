"""The update that a node gives back names the fields of the state with their types."""

from typing import Annotated, NotRequired, get_args, get_origin, get_type_hints

from khoailanggraph.modules.workflow import REState, REStateUpdate


def _without_reducer(annotation: object) -> object:
    """The type of a field, without the reducer that the graph reads from `Annotated` and without
    `NotRequired`, since every field of an update may be left out."""
    if get_origin(annotation) in {Annotated, NotRequired}:
        return _without_reducer(get_args(annotation)[0])
    return annotation


# The inputs of a run, which no node rewrites.
# What no node rewrites. The intent gains the answers that the user gave about it.
RUN_INPUTS = {"project_id", "run_config"}


def test_an_update_has_every_field_of_the_state_but_the_inputs_with_the_same_type() -> None:
    state_fields = {
        name: _without_reducer(annotation)
        for name, annotation in get_type_hints(REState, include_extras=True).items()
        if name not in RUN_INPUTS
    }

    assert get_type_hints(REStateUpdate) == state_fields


def test_every_field_of_an_update_may_be_left_out() -> None:
    assert REStateUpdate.__required_keys__ == frozenset()
