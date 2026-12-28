"""How an update changes the workflow state, as the graph applies it: a list with a reducer gains
the items of the update, every other field takes the value of the update. A walk uses this to know
the state after a step before the graph keeps it, and to tell a graph that goes on from a kept
state only what changed."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, get_args, get_origin, get_type_hints

from khoailanggraph.modules.workflow.requirements_graph.step.state import REState

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping


def _reducers() -> dict[str, Callable[[list[object], list[object]], list[object]]]:
    """The reducer of each field of the state that has one, read from its `Annotated` type."""
    return {
        name: get_args(annotation)[1]
        for name, annotation in get_type_hints(REState, include_extras=True).items()
        if get_origin(annotation) is Annotated
    }


_REDUCERS = _reducers()


def state_after(state: Mapping[str, object], update: Mapping[str, object]) -> dict[str, object]:
    """The state once the graph applied `update` to it."""
    after = dict(state)
    for name, value in update.items():
        reducer = _REDUCERS.get(name)
        before = after.get(name)
        after[name] = (
            reducer(before, value)
            if reducer is not None and isinstance(before, list) and isinstance(value, list)
            else value
        )
    return after


def update_between(before: Mapping[str, object], after: Mapping[str, object]) -> dict[str, object]:
    """The update that turns `before` into `after` when the graph applies it: the items that a
    list with a reducer gained at its end, and every other field whose value changed."""
    update: dict[str, object] = {}
    for name, value in after.items():
        old = before.get(name)
        if name in _REDUCERS and isinstance(old, list) and isinstance(value, list):
            if value[: len(old)] != old:
                msg = f"the list {name} lost items, which an update cannot do"
                raise ValueError(msg)
            if added := value[len(old) :]:
                update[name] = added
        elif name not in before or old != value:
            update[name] = value
    return update
