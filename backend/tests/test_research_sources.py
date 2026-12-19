"""How the time of one search is shared, and that the limits of the settings reach the sources."""

from __future__ import annotations

from datetime import timedelta

from khoailanggraph.tools.sources import search_time, sources_of
from support.settings import make_settings

RESEARCH = make_settings(
    research_academic_ratio=0.5,
    research_min_academic_time=timedelta(seconds=5),
    research_min_web_time=timedelta(seconds=1),
    research_join_margin=timedelta(seconds=5),
    research_last_request_margin=timedelta(seconds=2),
    academic_timeout=timedelta(seconds=10),
    tavily_timeout=timedelta(seconds=20),
    tavily_results_per_query=4,
    academic_results_per_query=2,
    academic_max_abstract_chars=100,
).research


def test_the_web_part_ends_in_time_to_join_the_hits() -> None:
    time = search_time(timedelta(seconds=60), RESEARCH)

    assert time.web == timedelta(seconds=55)
    assert time.academic == timedelta(seconds=30), "its share of the call"
    assert time.academic_end == timedelta(seconds=42), "a request that started last may end"


def test_a_short_call_still_leaves_time_for_each_part() -> None:
    time = search_time(timedelta(seconds=2), RESEARCH)

    assert (time.web, time.academic) == (timedelta(seconds=1), timedelta(seconds=5))


def test_each_source_has_its_own_limits() -> None:
    sources = sources_of(RESEARCH)

    assert sources.tavily.reader.timeout == timedelta(seconds=20)
    assert sources.tavily.results_per_query == 4
    assert sources.academic.arxiv.reader.timeout == timedelta(seconds=10)
    assert (sources.academic.arxiv.results_per_query, sources.academic.arxiv.max_text_chars) == (
        2,
        100,
    )


def test_only_arxiv_spaces_the_academic_requests() -> None:
    academic = sources_of(make_settings(arxiv_query_delay="3s").research).academic

    assert academic.arxiv.query_delay == timedelta(seconds=3)
    assert academic.openalex.query_delay == timedelta(0)
