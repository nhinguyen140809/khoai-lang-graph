"""How long a keyword search takes over a project twenty times the size of the projects of the
evals. It runs on a dev machine when the ranking changes (`pytest -m benchmark`), not on CI."""

from __future__ import annotations

import random
import time
from dataclasses import dataclass

import pytest

from khoailanggraph.shared.texts.keyword_ranking import parse_keyword_query, rank_by_keywords

# The projects of the evals of 2026-12-28 hold up to about 260 items.
_ITEM_COUNT = 5_000
# Their content is about 600 characters long, and a persona is up to about 6,000.
_MEAN_CHARS = 600
_LONGEST_CHARS = 6_000
_LONG_ITEM_EVERY = 50
_MAX_SECONDS = 0.1
_RUNS = 3
_WORDS = [
    "sinh",
    "viên",
    "đăng",
    "nhập",
    "tài",
    "khoản",
    "phòng",
    "học",
    "đặt",
    "lịch",
    "thư",
    "viện",
    "room",
    "booking",
    "study",
    "staff",
    "library",
    "cancel",
    "reminder",
    "schedule",
    "export",
    "report",
    "member",
    "volunteer",
    "garden",
    "plot",
    "fee",
    "translation",
    "request",
    "review",
    "approve",
    "deadline",
    "notice",
    "email",
    "phone",
    "queue",
]


@dataclass(frozen=True)
class _Field:
    name: str
    text: str
    weight: float


@dataclass(frozen=True)
class _Text:
    text_id: str
    fields: tuple[_Field, ...]


def _words(rng: random.Random, chars: int) -> str:
    text: list[str] = []
    while sum(len(word) + 1 for word in text) < chars:
        text.append(rng.choice(_WORDS))
    return " ".join(text)


def _texts() -> list[_Text]:
    rng = random.Random(0)  # noqa: S311 - made-up words, not a secret
    texts = []
    for index in range(_ITEM_COUNT):
        chars = _LONGEST_CHARS if index % _LONG_ITEM_EVERY == 0 else _MEAN_CHARS
        body = _words(rng, chars)
        third = len(body) // 3
        fields = (
            _Field("key", f"RR-{index:04d}", 4.0),
            _Field("title", _words(rng, 40), 2.0),
            *(
                _Field(f"field_{part}", body[part * third : (part + 1) * third], 1.0)
                for part in range(3)
            ),
        )
        texts.append(_Text(str(index), fields))
    return texts


@pytest.mark.benchmark
def test_a_search_over_five_thousand_items_takes_at_most_a_tenth_of_a_second() -> None:
    texts = _texts()
    query = parse_keyword_query('tai khoan "phòng học" -garden')
    seconds = []
    for _ in range(_RUNS):
        start = time.perf_counter()
        rank_by_keywords(texts, query, max_excerpt_chars=240)
        seconds.append(time.perf_counter() - start)

    assert min(seconds) <= _MAX_SECONDS, f"best of {_RUNS} runs: {min(seconds):.3f} s"
