"""The words for a model that a package keeps in files."""

from __future__ import annotations

import pytest

from khoailanggraph.shared.files.prompt_files import fill, strip_comments


def test_the_notes_of_the_editors_do_not_reach_the_model() -> None:
    assert strip_comments("Read<!-- was: Scan\nquickly --> the page.") == "Read the page."


def test_each_placeholder_gets_its_value() -> None:
    assert fill("{{ idea }} for {{ who }}: {{ idea }}", {"idea": "maps", "who": "us"}) == (
        "maps for us: maps"
    )


def test_a_value_is_data_and_is_not_filled_again() -> None:
    values = {"page": "{{ query }} {braces}", "query": "secret"}

    assert fill("Page: {{ page }}", values) == "Page: {{ query }} {braces}"


def test_a_placeholder_without_a_value_is_an_error() -> None:
    with pytest.raises(KeyError, match="query"):
        fill("{{ query }}", {})
