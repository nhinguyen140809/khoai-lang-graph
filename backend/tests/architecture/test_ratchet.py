"""What a rule says of a baseline that no longer fits the code."""

from __future__ import annotations

import pytest

from architecture.ratchet import Rule, fixed_breaks, new_breaks

ALLOWED = 400


def _rule(size: int, entry: int) -> Rule:
    """A rule that lets every module have `ALLOWED` lines, and one module with an entry."""
    return Rule(
        name="a module is short",
        advice="split it",
        find=lambda: {"module": size},
        baseline={"module": entry},
        allowed=ALLOWED,
    )


@pytest.mark.parametrize(
    ("size", "to_write"),
    [
        pytest.param(500, {}, id="as written"),
        pytest.param(450, {"module": 450}, id="smaller, still over the limit"),
        pytest.param(ALLOWED, {"module": 0}, id="at the limit"),
        pytest.param(120, {"module": 0}, id="under the limit"),
    ],
)
def test_an_entry_is_lowered_until_the_module_needs_none(
    size: int, to_write: dict[str, int]
) -> None:
    assert fixed_breaks(_rule(size, entry=500)) == to_write


def test_an_entry_for_a_size_that_every_module_may_have_is_removed() -> None:
    assert fixed_breaks(_rule(300, entry=300)) == {"module": 0}


def test_an_entry_lets_a_module_keep_its_size_but_not_grow() -> None:
    assert not new_breaks(_rule(500, entry=500))
    assert new_breaks(_rule(501, entry=500)) == {"module": 501}
