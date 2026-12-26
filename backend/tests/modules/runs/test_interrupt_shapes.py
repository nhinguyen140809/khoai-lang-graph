"""The options and the questions of an interrupt have the same fields where a checkpoint writes
them and where a run shows them."""

from typing import get_type_hints

import pytest
from pydantic import BaseModel

from khoailanggraph.modules.runs.infrastructure.api import schemas
from khoailanggraph.modules.workflow.requirements_graph.definition import definition_entries
from khoailanggraph.modules.workflow.requirements_graph.step.review_shapes import (
    AskedQuestion,
    ReviewOption,
)

SHAPES: list[tuple[type, type[BaseModel]]] = [
    (ReviewOption, schemas.InterruptOption),
    (AskedQuestion, schemas.InterruptQuestion),
    (definition_entries.QuestionChoice, schemas.QuestionChoice),
    (definition_entries.QuestionAnswer, schemas.QuestionAnswer),
]


@pytest.mark.parametrize(("written", "shown"), SHAPES, ids=lambda shape: shape.__name__)
def test_a_run_shows_every_field_that_a_checkpoint_writes_and_no_other(
    written: type, shown: type[BaseModel]
) -> None:
    assert set(get_type_hints(written)) == set(shown.model_fields)
