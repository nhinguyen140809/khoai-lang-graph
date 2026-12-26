#!/usr/bin/env python
"""Write the latest conversation of a database as text files, so that its runs can be read on the
web and compared with `git diff`.

    uv run python scripts/export_run.py data/demo.db ../docs/demo/run

A retry of a failed run is a run of its own, so every run of the conversation is written. The folder
gets summary.md (what ran, how long, what it cost, what failed), steps.jsonl (one step per line),
chat.md (messages and review decisions) and documents.md (what the agents wrote, each entry with its
trace links). summary.md also counts the entries and names those that lead to no evidence. Ids,
dates and times are left out, since they differ in every run. The text of web pages and the account
tables are not written: the files may be published.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

# Long enough to tell what went wrong; a validation error repeats the whole answer of the model.
ERROR_LENGTH = 300
# Fields that hold the text of a page someone else published.
WEB_TEXT_FIELDS = ("text",)
# The kinds of entry that are evidence themselves, and those that have to lead to one.
EVIDENCE_KINDS = ("interview_message", "source_document")
TRACED_KINDS = ("spec_requirement", "backlog_item")

Rows = list[sqlite3.Row]


def parsed(value: str | bytes | None) -> Any:  # noqa: ANN401 - older than the rule
    return None if value in (None, "", b"") else json.loads(value)


def seconds(start: str | None, end: str | None) -> float | None:
    if start is None or end is None:
        return None
    return round((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds(), 1)


def short(text: str | None) -> str | None:
    if text is None or len(text) <= ERROR_LENGTH:
        return text
    return text[:ERROR_LENGTH] + "..."


def undated(notes: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    if notes is None:
        return None
    return [{name: value for name, value in note.items() if name != "created_at"} for note in notes]  # noqa: PLR2004 - older than the rule


def step_usage(db: sqlite3.Connection, step_id: str) -> dict[str, float]:
    """What the calls of a step cost, as the ledger of the costs keeps it."""
    row = db.execute(
        "select coalesce(sum(input_tokens), 0) as input_tokens,"
        " coalesce(sum(output_tokens), 0) as output_tokens,"
        " coalesce(sum(cost_usd), 0) as cost_usd, coalesce(sum(duration_ms), 0) as duration_ms"
        " from cost_entries where source_id = ?",
        (step_id,),
    ).fetchone()
    return dict(row)


def step_records(db: sqlite3.Connection, runs: Rows) -> list[dict[str, Any]]:
    records = []
    for run in runs:
        rows = db.execute(
            "select * from run_steps where run_id = ? order by sequence", (run["id"],)
        )
        records += [
            {
                "run": run["number"],
                "sequence": row["sequence"],
                "node": row["node"],
                "stage": row["stage"],
                "status": row["status"],
                "iteration": row["iteration"],
                "model": row["model_id"],
                "llm_calls": row["llm_calls"],
                "usage": step_usage(db, row["id"]),
                "seconds": seconds(row["started_at"], row["finished_at"]),
                "notes": undated(parsed(row["notes_json"])),
                "error": short(row["error"]),
            }
            for row in rows
        ]
    return records


def totals(steps: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Calls, time and cost of each node, in the order the nodes first ran."""
    found: dict[str, dict[str, float]] = {}
    for step in steps:
        node = found.setdefault(
            step["node"], {"steps": 0, "failed": 0, "llm_calls": 0, "seconds": 0, "cost_usd": 0}
        )
        node["steps"] += 1
        node["failed"] += step["status"] == "failed"  # noqa: PLR2004 - older than the rule
        node["llm_calls"] += step["llm_calls"] or 0
        node["seconds"] += step["seconds"] or 0
        node["cost_usd"] += (step["usage"] or {}).get("cost_usd") or 0
    return found


def settings_lines(runs: Rows) -> list[str]:
    """The settings of the first run, and those of each later run that ran with other ones."""
    lines = []
    first = None
    for run in runs:
        found = parsed(run["run_config_json"])
        if found != first:
            shown = json.dumps(found, ensure_ascii=False)
            lines.append(f"- Settings from run {run['number']}: `{shown}`")
            first = found
    return lines


def entries_and_links(db: sqlite3.Connection, project_id: str) -> tuple[Rows, Rows]:
    """The entries of the project and the trace links between them."""
    entries = db.execute(
        "select id, key, kind from artifact_items where project_id = ? and deleted_at is null "
        "order by kind, key",
        (project_id,),
    ).fetchall()
    links = db.execute(
        "select * from trace_links where project_id = ? and deleted_at is null "
        "order by link_type, target_item_id",
        (project_id,),
    ).fetchall()
    return entries, links


def untraced(entries: Rows, links: Rows) -> list[str]:
    """The keys of the entries that should lead to evidence, along their links, and do not."""
    kinds = {entry["id"]: entry["kind"] for entry in entries}
    reached = {entry["id"] for entry in entries if entry["kind"] in EVIDENCE_KINDS}
    while (
        found := {link["source_item_id"] for link in links if link["target_item_id"] in reached}
        - reached
    ):
        reached |= found
    return [e["key"] for e in entries if kinds[e["id"]] in TRACED_KINDS and e["id"] not in reached]


def entry_lines(entries: Rows, links: Rows) -> list[str]:
    counts: dict[str, int] = {}
    for entry in entries:
        counts[entry["kind"]] = counts.get(entry["kind"], 0) + 1
    lines = ["", "## Entries", "", "| Kind | Count |", "| --- | ---: |"]
    lines += [f"| {kind} | {count} |" for kind, count in counts.items()]
    missing = untraced(entries, links)
    traced = sum(entry["kind"] in TRACED_KINDS for entry in entries)
    lines += [
        "",
        f"- Trace links: {len(links)}",
        f"- Requirements and backlog entries that lead to evidence: {traced - len(missing)} of "
        f"{traced}" + (f" (not: {', '.join(missing)})" if missing else ""),
    ]
    return lines


def summary(runs: Rows, steps: list[dict[str, Any]], entries: Rows, links: Rows) -> str:
    run = runs[-1]
    nodes = totals(steps)
    models = sorted({step["model"] for step in steps if step["model"]})
    lines = [
        "# Run summary",
        "",
        f"- Workflow: {run['workflow_name']} v{run['workflow_version']}",
        f"- Result: {run['status']}, stage {run['current_stage']}",
        f"- Runs: {len(runs)} (a retry of a failed run counts as one)",
        f"- Models: {', '.join(models)}",
        f"- Steps: {len(steps)}, failed: {sum(n['failed'] for n in nodes.values()):.0f}",
        f"- Cost: {sum(n['cost_usd'] for n in nodes.values()):.2f} USD",
        *settings_lines(runs),
        "",
        "| Node | Steps | Failed | Model calls | Seconds | Cost (USD) |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    lines += [
        f"| {name} | {n['steps']:.0f} | {n['failed']:.0f} | {n['llm_calls']:.0f} "
        f"| {n['seconds']:.0f} | {n['cost_usd']:.3f} |"
        for name, n in nodes.items()
    ]
    lines += entry_lines(entries, links)
    failures = [step for step in steps if step["error"]]
    if failures:
        lines += ["", "## Failures", ""]
        lines += [
            f"- Run {step['run']}, step {step['sequence']}, {step['node']}: "
            + " ".join(step["error"].split())
            for step in failures
        ]
    return "\n".join(lines) + "\n"


def chat(db: sqlite3.Connection, runs: Rows) -> str:
    lines = ["# Chat and reviews", "", "## Messages", ""]
    messages = db.execute(
        "select * from messages where thread_id = ? order by sequence", (runs[-1]["thread_id"],)
    )
    for message in messages:
        lines += [f"**{message['agent_role'] or message['author']}:** {message['content']}", ""]
    lines += ["## Reviews", ""]
    reviews = db.execute(
        "select i.node, i.questions_json, d.option, d.feedback, d.answers_json from interrupts i "
        "left join human_decisions d on d.interrupt_id = i.id "
        "join runs r on r.id = i.run_id where r.thread_id = ? order by i.created_at",
        (runs[-1]["thread_id"],),
    )
    for review in reviews:
        decision = {
            "questions": parsed(review["questions_json"]),
            "option": review["option"],
            "feedback": review["feedback"],
            "answers": parsed(review["answers_json"]),
        }
        text = json.dumps(decision, ensure_ascii=False, indent=2)
        lines += [f"### {review['node']}", "", "```json", text, "```", ""]
    return "\n".join(lines)


def fields(content: dict[str, Any] | None) -> list[str]:
    found = content or {}
    web = found.get("origin") == "web"  # noqa: PLR2004 - older than the rule
    lines = []
    for name, value in found.items():
        if value in (None, "", [], {}) or (web and name in WEB_TEXT_FIELDS):
            continue
        shown = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        lines.append(f"- {name}: " + " ".join(str(shown).split()))
    return lines


def link_lines(item_id: str, keys: dict[str, str], links: Rows) -> list[str]:
    """The links an entry makes: one line for each type, with the words it quotes."""
    found: dict[str, list[str]] = {}
    for link in links:
        if link["source_item_id"] != item_id or link["target_item_id"] not in keys:
            continue
        quote = f' "{" ".join(link["target_quote"].split())}"' if link["target_quote"] else ""
        found.setdefault(link["link_type"], []).append(keys[link["target_item_id"]] + quote)
    return [f"- link {kind}: {', '.join(sorted(targets))}" for kind, targets in found.items()]


def documents(db: sqlite3.Connection, project_id: str, entries: Rows, links: Rows) -> str:
    keys = {entry["id"]: entry["key"] for entry in entries}
    lines = ["# Documents", ""]
    artifacts: Rows = db.execute(
        "select * from artifacts where project_id = ? and deleted_at is null "
        "order by created_at, title",
        (project_id,),
    ).fetchall()
    for artifact in artifacts:
        lines += [f"## {artifact['title']}", ""]
        if artifact["summary"]:
            lines += [artifact["summary"], ""]
        lines += [*fields(parsed(artifact["content_json"])), ""]
        items = db.execute(
            "select * from artifact_items where artifact_id = ? and deleted_at is null "
            "order by position, key",
            (artifact["id"],),
        )
        for item in items:
            lines += [f"### {item['key']} ({item['kind']})", ""]
            lines += [
                *fields(parsed(item["content_json"])),
                *link_lines(item["id"], keys, links),
                "",
            ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Write the latest conversation of a database as text."
    )
    parser.add_argument("database", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error(f"no database at {args.database}")

    db = sqlite3.connect(f"file:{args.database.resolve()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    latest = db.execute("select * from runs order by created_at desc limit 1").fetchone()
    if latest is None:
        print("The database holds no run.", file=sys.stderr)
        return 1
    runs: Rows = db.execute(
        "select * from runs where thread_id = ? order by number", (latest["thread_id"],)
    ).fetchall()

    steps = step_records(db, runs)
    entries, links = entries_and_links(db, latest["project_id"])
    files = {
        "summary.md": summary(runs, steps, entries, links),
        "steps.jsonl": "".join(json.dumps(step, ensure_ascii=False) + "\n" for step in steps),
        "chat.md": chat(db, runs),
        "documents.md": documents(db, latest["project_id"], entries, links),
    }
    args.folder.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (args.folder / name).write_text(text, encoding="utf-8")
        print(args.folder / name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
