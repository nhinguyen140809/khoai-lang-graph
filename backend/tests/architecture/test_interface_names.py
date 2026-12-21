"""The rule on the names of interfaces finds the names of a pattern, and only those."""

from __future__ import annotations

import pytest

from architecture.interface_names import has_pattern_name


@pytest.mark.parametrize(
    ("name", "found"),
    [
        ("ArtifactSinkPort", True),
        ("IArtifactSink", True),
        ("ArtifactSink", False),
        ("Index", False),
        ("I", False),
    ],
)
def test_a_name_of_the_pattern_is_found(name: str, *, found: bool) -> None:
    assert has_pattern_name(name) is found
