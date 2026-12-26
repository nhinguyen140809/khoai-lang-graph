#!/usr/bin/env python
"""Ask the document search about the topics of `evals/search_topics.json` and say how well it did,
so that a change of the search can be compared with what was before it.

    uv run python scripts/measure_search.py                      # ask and print the table
    uv run python scripts/measure_search.py --save after.json    # keep the hits as well
    uv run python scripts/measure_search.py --load before.json   # print a kept run again
    uv run python scripts/measure_search.py --grade              # let the model say who speaks

It asks the real sources: one or two Tavily searches for each topic. With `--grade` it also
calls the model of the corpus builder once for each topic. The measures are rough, they do not say
whether a document is worth keeping:

- on topic: the part of the shown hits whose title or text has two words of the query
- sources: how many publishers the shown hits have
- specialists: the part of the shown hits that are papers or come from a site where people
  write, as listed for the kinds of document
- voices: with `--grade`, the part of the shown hits in which people speak or are reported, in
  the order of the search and then in the order of the labels
"""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean
from typing import TYPE_CHECKING, TypedDict

from khoailanggraph.composition.document_search import make_document_search
from khoailanggraph.composition.settings import get_settings
from khoailanggraph.modules.model_access.adapters import load_registry, model_clients
from khoailanggraph.modules.workflow.requirements_graph.research.document_kinds import KINDS
from khoailanggraph.modules.workflow.requirements_graph.research.page_grading import (
    HEARD,
    PageLabels,
    Voice,
    best_first,
    voices_of,
)
from khoailanggraph.shared.agents.model_client import ReasoningMode
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.search.hits import host_of

if TYPE_CHECKING:
    from khoailanggraph.composition.settings import Settings
    from khoailanggraph.modules.model_access import ModelClients
    from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
        AgentSettings,
    )
    from khoailanggraph.shared.agents.chat_messages import AssistantMessage, ChatMessage
    from khoailanggraph.shared.search.contract import SearchHit

TOPICS = Path(__file__).parent.parent / "evals" / "search_topics.json"
WORKERS = 2
MODEL_WORKERS = 6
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
    voices: list[Voice]
    failed: list[str]
    seconds: float


def ask(topics: list[Topic], settings: Settings) -> list[Answer]:
    search = make_document_search(settings.research, settings.runs.tool_timeout)

    def answer(topic: Topic) -> Answer:
        started = time.monotonic()
        result = search.search([topic["query"]], {"route": topic["source_type"]})
        seconds = round(time.monotonic() - started, 1)
        return {
            **topic,
            "hits": result.hits,
            "voices": [],
            "failed": list(result.failed),
            "seconds": seconds,
        }

    with ThreadPoolExecutor(WORKERS) as pool:
        return list(pool.map(answer, topics))


def grade(answers: list[Answer], clients: ModelClients, limits: AgentSettings) -> list[Answer]:
    model = clients.of_role(AgentRole("corpus_builder"))

    def chat(messages: list[ChatMessage]) -> AssistantMessage:
        return model.turn(messages, [PageLabels], ReasoningMode.OFF)

    def graded(answer: Answer) -> Answer:
        voices = voices_of(chat, answer["idea"], answer["query"], answer["hits"], limits)
        return {**answer, "voices": voices}

    with ThreadPoolExecutor(MODEL_WORKERS) as pool:
        return list(pool.map(graded, answers))


def voices_shown(answer: Answer, shown: int) -> tuple[float, float]:
    """The part of the `shown` first hits with a voice, before and after the labels order them."""
    ordered = [voice for _, voice in best_first(answer["hits"], answer["voices"])]
    before, after = (
        mean(voice in HEARD for voice in voices[:shown]) if voices else 0.0
        for voices in (answer["voices"], ordered)
    )
    return before, after


def report_voices(answers: list[Answer], shown: int) -> None:
    row = "{:<20}{:>8}{:>8}  {}"
    print("\n" + row.format("topic", "voices", "ordered", "labels of all hits"))
    for answer in answers:
        counts = ", ".join(f"{voice} {n}" for voice, n in Counter(answer["voices"]).items())
        print(
            row.format(
                answer["key"], *(f"{part:.2f}" for part in voices_shown(answer, shown)), counts
            )
        )
    totals = [
        mean(column)
        for column in zip(*(voices_shown(answer, shown) for answer in answers), strict=True)
    ]
    print(row.format("mean", *(f"{part:.2f}" for part in totals), ""))


def is_on_topic(query: str, hit: SearchHit) -> bool:
    said = f"{hit['title']} {hit['text']}".lower()
    return sum(word in said for word in query.lower().split()) >= WORDS_ON_TOPIC


def is_specialist(hit: SearchHit) -> bool:
    return host_of(hit["url"]).endswith((*PAPER_HOSTS, *VOICE_HOSTS))


def measures(answer: Answer, shown_pages: int) -> tuple[float, float, float]:
    shown = answer["hits"][:shown_pages]
    if not shown:
        return 0.0, 0.0, 0.0
    return (
        mean(is_on_topic(answer["query"], hit) for hit in shown),
        float(len({hit["publisher"] for hit in shown})),
        mean(is_specialist(hit) for hit in shown),
    )


def report(answers: list[Answer], shown_pages: int) -> None:
    row = "{:<20}{:<15}{:>5}{:>10}{:>9}{:>13}{:>9}  {}"
    print(
        row.format(
            "topic", "kind", "hits", "on topic", "sources", "specialists", "seconds", "failed"
        )
    )
    for answer in answers:
        on_topic, sources, specialists = measures(answer, shown_pages)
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
    totals = [
        mean(column)
        for column in zip(*(measures(answer, shown_pages) for answer in answers), strict=True)
    ]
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


def save(answers: list[Answer], file: Path | None) -> None:
    if file:
        file.write_text(json.dumps(answers, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--save", type=Path, help="write the hits to this file")
    parser.add_argument("--load", type=Path, help="print the hits of this file instead of asking")
    parser.add_argument("--grade", action="store_true", help="let the model say who speaks")
    options = parser.parse_args()
    settings = get_settings()
    shown_pages = settings.agents.corpus_search_max_shown_pages
    if options.load:
        answers = json.loads(options.load.read_text(encoding="utf-8"))
    else:
        answers = ask(json.loads(TOPICS.read_text(encoding="utf-8")), settings)
        # Kept before the model is asked, so that a failure there does not cost the searches.
        save(answers, options.save)
    report(answers, shown_pages)
    if options.grade:
        answers = grade(
            answers, model_clients(load_registry(settings.llm), settings.llm), settings.agents
        )
        save(answers, options.save)
    if any(answer["voices"] for answer in answers):
        report_voices(answers, shown_pages)


if __name__ == "__main__":
    main()
