"""The documents of the research corpus: which ones a search adds to those the project has."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.items import SourceDocumentContent
from khoailanggraph.modules.artifacts.domain.content.items.source_document import SourceOrigin
from khoailanggraph.modules.workflow.requirements_graph.definition import value_lists
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    NewSource,
)
from khoailanggraph.modules.workflow.requirements_graph.research.upload_hits import (
    UPLOAD_PUBLISHER,
    UPLOAD_SCHEME,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.workflow.application.ports import ItemRecord

# How much of a document the corpus shows of it, when the system and not the model writes it.
SOURCE_EXCERPT_LENGTH = 400

# The title of the research corpus that a step creates when the project has none.
CORPUS_TITLE = "Research corpus"
# The summary of the corpus, by the number of its documents.
_CORPUS_SUMMARY = "{count} documents"


def corpus_summary(count: int) -> str:
    """The summary of a corpus of `count` documents."""
    return _CORPUS_SUMMARY.format(count=count)


def new_pages[PageT: Mapping[str, object]](
    pages: Sequence[PageT], held: Sequence[ItemRecord]
) -> list[PageT]:
    """The pages that are not in the corpus yet, told by their address."""
    known = {content_of(source, SourceDocumentContent).url for source in held}
    return [page for page in pages if str(page.get("url", "")) not in known]


def with_every_upload(
    chosen: Sequence[NewSource], uploaded: Sequence[Mapping[str, object]]
) -> list[NewSource]:
    """The chosen sources, led by every document of the user that the choice left out: what the
    user put in the project is read whatever the curation made of the search."""
    kept = {source.url for source in chosen}
    left_out = [
        _source_of(
            hit,
            ref=f"UPLOAD-{number:03d}",
            title=f"Document {number}",
            publisher=UPLOAD_PUBLISHER,
            reason="Uploaded to the project.",
        )
        for number, hit in enumerate(uploaded, 1)
        if str(hit.get("url", "")) not in kept
    ]
    return [*left_out, *chosen]


def best_pages(pages: Sequence[Mapping[str, object]], wanted: int) -> list[NewSource]:
    """The first pages of a search, for a model that kept none of them."""
    return [
        _source_of(
            hit,
            ref=f"SRC-{number:03d}",
            title=f"Source {number}",
            publisher="web",
            reason="Kept automatically: top search result for the plan topics.",
        )
        for number, hit in enumerate(pages[: max(1, wanted)], 1)
    ]


def origin_of(url: str) -> SourceOrigin:
    """Where a document comes from, told by its address."""
    return SourceOrigin.UPLOAD if url.startswith(UPLOAD_SCHEME) else SourceOrigin.WEB


def _source_of(
    hit: Mapping[str, object], *, ref: str, title: str, publisher: str, reason: str
) -> NewSource:
    """A page as a source of the corpus; `title` and `publisher` stand in for the ones it lacks."""
    url, text = str(hit.get("url", "")), str(hit.get("text", "") or "")
    return NewSource(
        ref=ref,
        title=str(hit.get("title", "") or title),
        url=url,
        publisher=str(hit.get("publisher", "") or publisher),
        source_type=value_lists.OTHER_SOURCE_TYPE,
        year=str(hit.get("year", "") or ""),
        excerpt=text[:SOURCE_EXCERPT_LENGTH],
        text=text,
        relevance_reason=reason,
        origin=origin_of(url),
    )
