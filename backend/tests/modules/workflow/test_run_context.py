"""The nodes of a run read the data they need as elements of the context, each by its class."""

from __future__ import annotations

from dataclasses import replace

import pytest

from khoailanggraph.modules.workflow import InterviewWindow, ThreadMessages, run_elements
from support.run_context import fake_run_context

HISTORY = ("user: the first message",)


def test_a_node_reads_an_element_by_its_class() -> None:
    context = fake_run_context().with_elements(ThreadMessages(history=HISTORY))

    assert context.element(ThreadMessages).history == HISTORY


def test_an_added_element_takes_the_place_of_the_one_of_its_class() -> None:
    context = fake_run_context().with_elements(InterviewWindow(max_messages=2))

    assert context.element(InterviewWindow) == InterviewWindow(max_messages=2)


def test_an_element_that_the_run_did_not_add_is_refused_by_its_name() -> None:
    context = replace(fake_run_context(), elements=run_elements())

    with pytest.raises(LookupError, match="ThreadMessages"):
        context.element(ThreadMessages)
