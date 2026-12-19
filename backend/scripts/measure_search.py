#!/usr/bin/env python
"""Ask the document search about the topics of `evals/search_topics.json` and say how well it did,
so that a change of the search can be compared with what was before it.

    uv run python scripts/measure_search.py                      # ask and print the table
    uv run python scripts/measure_search.py --save after.json    # keep the hits as well
    uv run python scripts/measure_search.py --load before.json   # print a kept run again

It asks the real sources: one or two Tavily searches for each topic, and no model. The measures are
rough, they do not say whether a document is worth keeping:

- on topic: the part of the shown hits whose title or text has two words of the query
- sources: how many publishers the shown hits have
- specialists: the part of the shown hits that are papers or come from a site where people
  write, as listed for the kinds of document
"""

from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean
from typing import TYPE_CHECKING, TypedDict

from khoailanggraph.agents.requirements_engineering.corpus_search import HITS_SHOWN_PER_SEARCH
from khoailanggraph.settings import get_settings
from khoailanggraph.shared.search.hits import host_of
from khoailanggraph.tools.document_kinds import KINDS
from khoailanggraph.tools.document_search import make_document_search

if TYPE_CHECKING:
    from khoailanggraph.shared.search.contract import SearchHit

TOPICS = Path(__file__).parent.parent / "evals" / "search_topics.json"
WORKERS = 2
WORDS_ON_TOPIC = 2
PAPER_HOSTS = ("doi.org", "openalex.org", "arxiv.org")
VOICE_HOSTS = tuple(
    site for kind in KINDS.values() for hints in kind.hints.values() for site in hints.sites
)


class Topic(TypedDict):
    key: str
    idea: str
    query: str
    source_type: str


class Answer(Topic):
    hits: list[SearchHit]
    failed: list[str]
    seconds: float


def ask(topics: list[Topic]) -> list[Answer]:
    settings = get_settings()
    search = make_document_search(settings.research, settings.runs.tool_timeout)

    def answer(topic: Topic) -> Answer:
        started = time.monotonic()
        result = search.search([topic["query"]], {"route": topic["source_type"]})
        seconds = round(time.monotonic() - started, 1)
        return {**topic, "hits": result.hits, "failed": list(result.failed), "seconds": seconds}

    with ThreadPoolExecutor(WORKERS) as pool:
        return list(pool.map(answer, topics))


def is_on_topic(query: str, hit: SearchHit) -> bool:
    said = f"{hit['title']} {hit['text']}".lower()
    return sum(word in said for word in query.lower().split()) >= WORDS_ON_TOPIC


def is_specialist(hit: SearchHit) -> bool:
    return host_of(hit["url"]).endswith((*PAPER_HOSTS, *VOICE_HOSTS))


def measures(answer: Answer) -> tuple[float, float, float]:
    shown = answer["hits"][:HITS_SHOWN_PER_SEARCH]
    if not shown:
        return 0.0, 0.0, 0.0
    return (
        mean(is_on_topic(answer["query"], hit) for hit in shown),
        float(len({hit["publisher"] for hit in shown})),
        mean(is_specialist(hit) for hit in shown),
    )


def report(answers: list[Answer]) -> None:
    row = "{:<20}{:<15}{:>5}{:>10}{:>9}{:>13}{:>9}  {}"
    print(
        row.format(
            "topic", "kind", "hits", "on topic", "sources", "specialists", "seconds", "failed"
        )
    )
    for answer in answers:
        on_topic, sources, specialists = measures(answer)
        print(
            row.format(
                answer["key"],
                answer["source_type"],
                len(answer["hits"]),
                f"{on_topic:.2f}",
                f"{sources:.0f}",
                f"{specialists:.2f}",
                answer["seconds"],
                ", ".join(answer["failed"]),
            )
        )
    totals = [mean(column) for column in zip(*map(measures, answers), strict=True)]
    print(
        row.format(
            "mean",
            "",
            round(mean(len(answer["hits"]) for answer in answers)),
            f"{totals[0]:.2f}",
            f"{totals[1]:.1f}",
            f"{totals[2]:.2f}",
            round(mean(answer["seconds"] for answer in answers), 1),
            "",
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--save", type=Path, help="write the hits to this file")
    parser.add_argument("--load", type=Path, help="print the hits of this file instead of asking")
    options = parser.parse_args()
    if options.load:
        answers = json.loads(options.load.read_text(encoding="utf-8"))
    else:
        answers = ask(json.loads(TOPICS.read_text(encoding="utf-8")))
    if options.save:
        options.save.write_text(json.dumps(answers, indent=2), encoding="utf-8")
    report(answers)


if __name__ == "__main__":
    main()
