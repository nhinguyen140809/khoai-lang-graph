"""The trace of a run as a page: what each step did and used, what it noted and what it asked.

It is read from the steps and the checkpoints that the API keeps, not from the spans, so it names
the steps as the product does."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from khoailanggraph_evals.markdown import field_lines, one_line, words

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from khoailanggraph_evals.records import Record

MS_PER_S = 1000
COST_DIGITS = 4
TOKENS = ("input_tokens", "output_tokens", "cache_read_tokens")
STEP_COLUMNS = (
    "#",
    "Node",
    "Status",
    "Model",
    "Model calls",
    *map(words, TOKENS),
    "Cost (USD)",
    "Time (s)",
)
DECISION_FIELDS = ("option", "feedback", "answers")


def _usage(usage: Mapping[str, Any]) -> str:
    tokens = ", ".join(f"{words(name).lower()} {usage.get(name, 0)}" for name in TOKENS)
    return (
        f"{tokens}. Cost: {usage.get('cost_usd', 0):.{COST_DIGITS}f} USD. "
        f"Time: {usage.get('duration_ms', 0) / MS_PER_S:.0f} s."
    )


def _row(step: Mapping[str, Any]) -> str:
    usage = step["usage"] or {}
    cells = [
        str(step["sequence"]),
        step["node"],
        step["status"],
        step["model_id"] or "",
        str(step["llm_calls"]),
        *(str(usage.get(name, 0)) for name in TOKENS),
        f"{usage.get('cost_usd', 0):.{COST_DIGITS}f}",
        f"{usage.get('duration_ms', 0) / MS_PER_S:.1f}",
    ]
    return "| " + " | ".join(cells) + " |"


def _notes(step: Mapping[str, Any]) -> Iterator[str]:
    if not step["notes"] and not step["error"]:
        return
    yield f"\n#### {step['sequence']}. {step['node']} ({step['status']})\n"
    for note in step["notes"]:
        kind = f"{words(note['kind'])} {note['tool']}" if note["tool"] else words(note["kind"])
        yield f"- {kind}: {one_line(note['text'])}"
    if step["error"]:
        yield f"- Error: {one_line(step['error'])}"


def _checkpoint(interrupt: Mapping[str, Any]) -> Iterator[str]:
    yield f"\n#### {interrupt['node']}: {interrupt['purpose']} ({interrupt['status']})\n"
    yield f"- Prompt: {one_line(interrupt['prompt'])}"
    for question in interrupt["questions"]:
        choices = ", ".join(one_line(choice["label"]) for choice in question.get("choices", []))
        asked = f"- Question `{question['key']}`: {one_line(question['prompt'])}"
        yield f"{asked} Choices: {choices}." if choices else asked
    labels = ", ".join(one_line(option["label"]) for option in interrupt["options"])
    if labels:
        yield f"- Options: {labels}"
    decision = interrupt["decision"] or {}
    chosen = {name: decision[name] for name in DECISION_FIELDS if decision.get(name)}
    yield from field_lines("Decision", chosen)


def _run(run: Mapping[str, Any], project: Mapping[str, Any]) -> Iterator[str]:
    yield f"\n## Run {run['number']}\n"
    yield (
        f"Status: {run['status']}, at stage {run['current_stage']}, "
        f"after {run['iteration_count']} reworks and {run['step_count']} steps."
    )
    if run["error"]:
        yield f"\nError: {run['error']['code']}: {one_line(run['error']['message'])}"
    yield f"\nUsed: {_usage(run['usage'] or {})}"
    steps = project["steps"].get(run["id"], [])
    yield "\n### Steps\n"
    yield "| " + " | ".join(STEP_COLUMNS) + " |"
    yield "|" + "---|" * len(STEP_COLUMNS)
    yield from map(_row, steps)
    yield "\n### Notes"
    for step in steps:
        yield from _notes(step)
    interrupts = project["interrupts"].get(run["id"], [])
    if interrupts:
        yield "\n### Checkpoints"
    for interrupt in interrupts:
        yield from _checkpoint(interrupt)


def as_trace(project: Mapping[str, Any], record: Record) -> str:
    """The trace of every run of a project as a page."""
    job = record.job
    lines = [
        f"# {job.case.title}: {job.variant_name}, repeat {job.repeat}, trace",
        (
            "\nThe steps of each run in order, with what they used, the notes of the agents "
            "and the questions of the checkpoints. The documents of the run are on their own page."
        ),
    ]
    for run in project["runs"]:
        lines += _run(run, project)
    return "\n".join(lines) + "\n"
