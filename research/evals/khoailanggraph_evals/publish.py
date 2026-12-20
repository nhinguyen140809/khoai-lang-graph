"""Writes each run as pages of text that may be shared.

The raw results are not for that: the database and the spans are large, and they hold whole web
pages of other people. What is written is what the agents wrote, with the address of each source and
the passage quoted from it, and the steps that led to it. The JSON is for a later measurement or a
judge, the Markdown pages for a reader."""

from __future__ import annotations

import json
import operator
from typing import TYPE_CHECKING, Any

from khoailanggraph_evals.markdown import field_lines, one_line, words
from khoailanggraph_evals.records import recorded_runs
from khoailanggraph_evals.trace_page import as_trace

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping
    from pathlib import Path

    from khoailanggraph_evals.records import Record

RUNS = "runs"
TRACE_SUFFIX = "-trace"
# The text of a page belongs to its author, and may name private people.
NOT_KEPT = {"source_document": {"text"}}
# Says nothing to a reader.
NOT_SHOWN = {"face", "scores"}
TITLE_FIELDS = ("title", "name")
INTERVIEW_MESSAGE = "interview_message"


def without_pages(project: Mapping[str, Any]) -> dict[str, Any]:
    """The project without the text of the pages that the agents read."""
    items = [
        {
            **item,
            "content": {
                name: value
                for name, value in item["content"].items()
                if name not in NOT_KEPT.get(item["kind"], set())
            },
        }
        for item in project["items"]
    ]
    return {**project, "items": items}


def _item(item: Mapping[str, Any], names: Mapping[str, str]) -> Iterator[str]:
    content = item["content"]
    if item["kind"] == INTERVIEW_MESSAGE:
        speaker = names.get(content["speaker"], words(content["speaker"]))
        yield f"- **{speaker}:** {one_line(content['content'])}"
        return
    title = next((content[field] for field in TITLE_FIELDS if content.get(field)), "")
    heading = f"{words(item['kind'])}: {one_line(title)}" if title else words(item["kind"])
    yield f"\n### {heading} ({item['key']}, {item['review_status']})\n"
    for field, value in content.items():
        if field not in NOT_SHOWN and field not in TITLE_FIELDS:
            yield from field_lines(words(field), value)


def _speakers(content: Mapping[str, Any]) -> dict[str, str]:
    """The name of each participant of a conversation, by the key its messages carry."""
    return {person["key"]: person["name"] for person in content.get("participants", [])}


def as_markdown(project: Mapping[str, Any], record: Record) -> str:
    """The documents of one run as a page."""
    case = record.job.case
    lines = [
        f"# {case.title}: {record.job.variant_name}, repeat {record.job.repeat}",
        (
            f"\nStatus: {record.status}. Cost: {record.cost_usd:.2f} USD. "
            f"Time: {record.duration_s:.0f} s. Code: `{record.job.code.commit}`."
        ),
        "\nThe interviewees are simulated. The text of the web pages is left out.",
        "\n## What the user said\n",
        f"- Idea: {one_line(case.idea)}",
    ]
    for review in record.reviews:
        lines.append(f"- Review `{review['checkpoint']}`, visit {review['visit']}:")
        for field in ("option", "feedback", "answers"):
            lines += field_lines(words(field), review.get(field), 1)
    lines += [f"- Message: {one_line(message)}" for message in case.messages]
    for artifact in project["artifacts"]:
        lines.append(f"\n## {one_line(artifact['title'])}\n")
        content = artifact.get("content") or {}
        for field, value in content.items():
            lines += field_lines(words(field), value)
        names = _speakers(content)
        # The keys of the messages of a conversation do not sort in the order they were said.
        for item in sorted(project["items"], key=operator.itemgetter("position")):
            if item["artifact_id"] == artifact["id"]:
                lines += _item(item, names)
    return "\n".join(lines) + "\n"


def publish(experiment: Path) -> list[Path]:
    """Write the documents and the trace of every recorded run; returns the pages for a reader."""
    written = []
    for folder, record in recorded_runs(experiment):
        job = record.job
        target = experiment / RUNS / job.variant_name / job.case.id
        target.mkdir(parents=True, exist_ok=True)
        project = without_pages(folder.project())
        name = f"r{job.repeat}"
        text = json.dumps(project, ensure_ascii=False, indent=1) + "\n"
        (target / f"{name}.json").write_text(text, "utf-8")
        documents = target / f"{name}.md"
        documents.write_text(as_markdown(project, record), "utf-8")
        trace = target / f"{name}{TRACE_SUFFIX}.md"
        trace.write_text(as_trace(project, record), "utf-8")
        written += [documents, trace]
    return written
