"""How a document that the user uploaded enters the research: as a search hit whose address names
its file under `UPLOAD_SCHEME`, which tells it apart from a page that a search found."""

from __future__ import annotations

UPLOAD_SCHEME = "upload://"
UPLOAD_PUBLISHER = "upload"


def upload_hit(title: str, filename: str, text: str) -> dict[str, str]:
    """An uploaded document as a search hit, in the shape of the hits of a search."""
    return {
        "title": title,
        "url": f"{UPLOAD_SCHEME}{filename}",
        "publisher": UPLOAD_PUBLISHER,
        "year": "",
        "text": text,
    }
