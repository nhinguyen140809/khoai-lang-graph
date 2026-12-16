"""A case table becomes parameters named after the cases, and a pending case is a strict
expected failure."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from support.params import as_params


@dataclass(frozen=True)
class _Case:
    name: str
    pending: str | None = None


def test_each_case_is_one_parameter_with_the_id_of_its_name() -> None:
    params = as_params([_Case("first"), _Case("second")])

    assert [param.id for param in params] == ["first", "second"]
    assert [param.values for param in params] == [(_Case("first"),), (_Case("second"),)]


def test_a_case_that_is_built_carries_no_mark() -> None:
    (param,) = as_params([_Case("built")])

    assert not param.marks


def test_a_pending_case_is_a_strict_expected_failure_with_its_reason() -> None:
    (param,) = as_params([_Case("not built", pending="#136")])

    (mark,) = param.marks
    assert mark.name == "xfail"
    assert mark.kwargs == {"strict": True, "reason": "#136"}


@pytest.mark.parametrize("case", as_params([_Case("one"), _Case("two", pending="later")]))
def test_the_parameters_run_under_parametrize(case: _Case) -> None:
    assert case.pending is None, "a pending case is expected to fail"
