"""Ways to fit a text in the space it has, and to find words in it."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

ELLIPSIS = "..."


def collapse_whitespace(text: str) -> str:
    """The text on one line, with one space between its words."""
    return " ".join(text.split())


def comparable_text(text: str) -> str:
    """The text on one line in lower case, so that two texts that differ only in case or spacing
    are equal."""
    return collapse_whitespace(text).casefold()


def tidy_lines(text: str) -> str:
    """The text with its lines and their indentation kept: no space at the end of a line, and no
    more than one empty line in a row."""
    lines = "\n".join(line.rstrip() for line in text.splitlines())
    return re.sub(r"\n{3,}", "\n\n", lines).strip("\n")


def find_words(text: str, words: str) -> str | None:
    """The words as the text writes them, on one line, or None when the text does not have them one
    after another. Upper and lower case count the same, and so do a space and a line break."""
    pattern = r"\s+".join(re.escape(word) for word in words.split())
    found = re.search(pattern, text, re.IGNORECASE) if pattern else None
    return None if found is None else collapse_whitespace(found.group())


def truncate(text: str, max_chars: int) -> str:
    """The first `max_chars` characters of the text, followed by `...` when some are left out."""
    return text if len(text) <= max_chars else text[:max_chars].rstrip() + ELLIPSIS


def shorten(text: str, max_chars: int) -> str:
    """The text on one line of at most `max_chars` characters, the `...` at its end included. It is
    cut after a whole word, unless the last word takes more than half of the space."""
    line = collapse_whitespace(text)
    if len(line) <= max_chars:
        return line
    cut = line[: max_chars - len(ELLIPSIS)]
    space = cut.rfind(" ")
    if space > max_chars // 2:
        cut = cut[:space]
    return cut.rstrip(" ,;:-.") + ELLIPSIS


def shorten_to_sentence(text: str, max_chars: int) -> str:
    """The text, cut at the end of the last sentence that fits when it is longer than `max_chars`;
    a text of one long sentence is cut at a word."""
    text = text.strip()
    if len(text) <= max_chars:
        return text
    head = text[:max_chars]
    end = max(head.rfind(mark) for mark in (". ", "? ", "! "))
    if end > max_chars // 2:
        return head[: end + 1]
    return head[: head.rfind(" ")].rstrip(",;:") + ELLIPSIS


# Where a sentence ends: after a full stop, a question or an exclamation mark, or at an empty
# line. A single line break does not end one, since a document may wrap a sentence over lines.
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n\s*\n")


def nearest_sentence(text: str, words: str) -> str | None:
    """The sentence of the text, on one line, that is most like the words; None for a text
    without one."""
    sentences = [collapse_whitespace(part) for part in _SENTENCE_END.split(text)]
    wanted = comparable_text(words)
    return max(
        (sentence for sentence in sentences if sentence),
        key=lambda sentence: SequenceMatcher(None, wanted, sentence.casefold()).ratio(),
        default=None,
    )


def page_of(text: str, start: int, max_chars: int) -> str:
    """The part of the text from `start` of at most `max_chars` characters, cut after a whole word
    unless the text ends sooner or the last word takes more than half of the space."""
    part = text[start : start + max_chars]
    if start + max_chars >= len(text):
        return part
    space = max(part.rfind(" "), part.rfind("\n"))
    return part[: space + 1] if space > max_chars // 2 else part
