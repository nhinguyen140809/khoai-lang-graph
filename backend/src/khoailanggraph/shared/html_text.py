"""The text that a person reads on an HTML page."""

from __future__ import annotations

import html
import re


def strip_tags(markup: str) -> str:
    """Visible text of one HTML fragment: tags dropped, entities decoded, spaces collapsed."""
    text = re.sub(r"<[^>]+>", " ", markup)
    return " ".join(html.unescape(text).split())


def page_text(page: str, max_chars: int | None = None) -> str:
    """Readable text of a whole page, without its scripts and styles, cut at `max_chars`."""
    without_noise = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", page)
    return strip_tags(without_noise)[:max_chars]
