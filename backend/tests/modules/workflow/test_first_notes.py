"""How many notes of an answer the user is told."""

from __future__ import annotations

from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import (
    NarratedOutput,
    StepNoteOutput,
)


def test_the_first_notes_of_an_output_are_taken_in_order() -> None:
    texts = ["I read.", "I compare.", "I write."]
    output = NarratedOutput(notes=[StepNoteOutput(kind="doing", text=text) for text in texts])

    assert output.first_notes(2) == [{"kind": "doing", "text": text} for text in texts[:2]]
