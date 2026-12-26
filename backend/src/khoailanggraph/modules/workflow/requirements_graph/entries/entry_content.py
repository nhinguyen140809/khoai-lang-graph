"""The content of an entry, read as the content model of its kind."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pydantic import BaseModel

    from khoailanggraph.modules.workflow.application.ports import ArtifactRecord, ItemRecord


def content_of[ContentT: BaseModel](
    record: ItemRecord | ArtifactRecord, model: type[ContentT]
) -> ContentT:
    """The content of `record` as `model`, the content model of its kind; a content that the
    model does not accept raises the error of the model."""
    return model.model_validate(record["content"])
