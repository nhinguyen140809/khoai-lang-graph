"""How a document that the user uploaded enters the research: as a search hit whose address names
its file under `UPLOAD_SCHEME`, which tells it apart from a page that a search found."""

from __future__ import annotations

from khoailanggraph.shared.search.contract import SearchHit

UPLOAD_SCHEME = "upload://"
UPLOAD_PUBLISHER = "upload"


def upload_hit(title: str, filename: str, text: str) -> SearchHit:
    """An uploaded document as a search hit, in the shape of the hits of a search."""
    return SearchHit(
        title=title,
        url=f"{UPLOAD_SCHEME}{filename}",
        publisher=UPLOAD_PUBLISHER,
        year="",
        text=text,
    )
