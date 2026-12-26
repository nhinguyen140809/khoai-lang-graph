"""A template of the workflow for an export: which documents a file takes, and in which formats
it may be made."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, NewType

if TYPE_CHECKING:
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind

# The key of a template in the workflow definition.
ExportTemplateKey = NewType("ExportTemplateKey", str)


@dataclass(frozen=True, slots=True, kw_only=True)
class ExportTemplate:
    """A template that the workflow definition lists. `formats` holds the names it lists, which
    may include formats that no renderer makes yet."""

    key: ExportTemplateKey
    title: str
    artifact_kinds: tuple[ArtifactKind, ...]
    formats: tuple[str, ...]
    # Whether the file is the traceability matrix between the documents instead of the documents.
    shows_traceability_matrix: bool = False
