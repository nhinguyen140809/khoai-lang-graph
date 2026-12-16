"""Cases of a data-driven test as the parameters of `pytest.mark.parametrize`.

A case is any object with a `name` and a `pending` attribute. The name becomes the id of the
test, so a failure names the case. A case whose `pending` holds a reason describes a behavior
that is not built yet: it still runs, it is expected to fail, and it fails the suite once it
passes, so the marker is removed in the change that builds the behavior.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

import pytest

if TYPE_CHECKING:
    from collections.abc import Iterable

    from _pytest.mark.structures import ParameterSet


class Case(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def pending(self) -> str | None: ...


def as_params(cases: Iterable[Case]) -> list[ParameterSet]:
    """One parameter for each case, with the id of its name and, for a pending case, a strict
    expected failure that gives the reason."""
    params = []
    for case in cases:
        marks = (
            [pytest.mark.xfail(strict=True, reason=case.pending)]
            if case.pending is not None
            else []
        )
        params.append(pytest.param(case, id=case.name, marks=marks))
    return params
