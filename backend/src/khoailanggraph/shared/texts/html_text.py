"""The text that a person reads on an HTML page."""

from __future__ import annotations

import html
import re

from trafilatura import extract

from khoailanggraph.shared.texts.plain_text import tidy_lines


def strip_tags(markup: str) -> str:
    """Visible text of one HTML fragment: tags dropped, entities decoded, spaces collapsed."""
    text = re.sub(r"<[^>]+>", " ", markup)
    return " ".join(html.unescape(text).split())


def page_text(page: str) -> str:
    """Every word of a whole page that a person can read: its scripts and styles are left out."""
    without_noise = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", page)
    return strip_tags(without_noise)


def main_text(page: str) -> str:
    """The content that a page is about, with its lines kept, without the menus, the cookie notice
    and the links around it. A page where no such content is found gives all of its words."""
    content = extract(page, favor_recall=True)
    return tidy_lines(content) if content else page_text(page)
