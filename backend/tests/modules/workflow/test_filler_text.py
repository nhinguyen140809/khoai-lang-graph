"""A text that only fills the place of an answer is refused, so that the model is asked again."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    CorpusBuilderOutput,
)


def _corpus(rationale: str) -> CorpusBuilderOutput:
    return CorpusBuilderOutput.model_validate(
        {
            "notes": [{"kind": "doing", "text": "Reading the pages."}],
            "report": "Kept none.",
            "selection_rationale": rationale,
            "sources": [],
        }
    )


@pytest.mark.parametrize("filler", ["placeholder", " Placeholder. ", "TBD", "N/A", "...", ""])
def test_a_filler_is_not_a_rationale(filler: str) -> None:
    with pytest.raises(ValidationError, match="say it in words"):
        _corpus(filler)


def test_a_rationale_may_speak_of_a_placeholder() -> None:
    text = "The placeholder pages were left out."

    assert _corpus(text).selection_rationale == text
