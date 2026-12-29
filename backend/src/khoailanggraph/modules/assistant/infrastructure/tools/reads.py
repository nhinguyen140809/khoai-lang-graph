"""The reads the assistant may make, and nothing else.

Each one answers one kind of question about the project in a few lines: what an item says, what a
document holds, how the last run ended, what is still open, where an item came from, which items
lack a link, what a term means, how the app is used, what a step does, and what is left of the
month's budget. The answer is capped, because it goes back into the prompt of the next round.
"""

from __future__ import annotations

from importlib import resources
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field, create_model
from yaml import safe_load

from khoailanggraph.modules.artifacts import ASSUMPTION_STATUS_FIELD, AssumptionValidationStatus
from khoailanggraph.modules.artifacts.adapters import item_directory, project_artifact_reads
from khoailanggraph.modules.trace_links.adapters import build_traceability, coverage_view
from khoailanggraph.modules.workflow import (
    NodeId,
    kinds,
    latest_definition,
    latest_link_types,
)
from khoailanggraph.shared.database.json_bytes import json_bytes
from khoailanggraph.shared.texts.plain_text import truncate

from .documents import artifacts_of, latest_artifact, list_documents, read_document
from .guide import page_list, read_guide
from .registry import Tool, ToolContext, assistant_read_tool, no_subjects
from .runs import budget_left, latest_run
from .terms import look_up_term
from .text import fields_of, fit, title_of

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping, Sequence

    from khoailanggraph.modules.artifacts import ItemEntry
    from khoailanggraph.modules.trace_links import Traceability
    from khoailanggraph.shared.kernel.workflow_kinds import ItemKind

# An assumption records no problem, so the definition gives it no issue rule; one that no one has
# verified yet still needs a decision, so it counts as open here.
_OPEN_ASSUMPTION = (ASSUMPTION_STATUS_FIELD, frozenset({AssumptionValidationStatus.UNVERIFIED}))


def _open_rules() -> dict[ItemKind, tuple[str, frozenset[str]]]:
    """For each kind of item that can be still open, the field that says so and its open values:
    the issue rules of the definition, and the unverified assumptions."""
    rules = {
        kind: (issue["status_field"], frozenset(issue["open_values"]))
        for kind, entry in latest_definition().documents.item_kinds().items()
        if (issue := entry["issue"]) is not None
    }
    rules[kinds.ASSUMPTION] = _OPEN_ASSUMPTION
    return rules


# The words of each tool live beside its code, as the words of a prompt do; the limits they name are
# filled in from the settings, so the words never disagree with what a tool returns.
_WORDS: dict[str, dict[str, str]] = safe_load(
    (resources.files(__package__) / "reads.yaml").read_text(encoding="utf-8")
)


async def _item_by_key(ctx: ToolContext, key: str) -> ItemEntry | None:
    return await project_artifact_reads(ctx.session).item_by_key(ctx.project.id, key)


async def read_item(ctx: ToolContext, key: str | None) -> str:
    """One item by its key: what it says, in its own fields."""
    if key is None or not key.strip():
        return "No key was given. Name the item by its key, such as REQ-003 or PER-001."
    item = await _item_by_key(ctx, key.strip())
    if item is None:
        return f"This project has no item with the key {key.strip()}."
    ctx.reads.note_item(item)
    ctx.reads.subject = item_directory(ctx.session).title_of(item)
    head = f"{item.key} ({item.kind}), id {item.id}, version {item.version}, {item.review_status}"
    return fit(
        head,
        fields_of(item.content, ctx.limits.assistant_item_max_field_chars),
        ctx.limits.assistant_item_max_chars,
    )


def _is_open(item: ItemEntry, rules: Mapping[ItemKind, tuple[str, frozenset[str]]]) -> bool:
    rule = rules.get(item.kind)
    if rule is None:
        return False
    status_field, open_values = rule
    status = item.content.get(status_field)
    return isinstance(status, str) and status in open_values


async def open_issues(ctx: ToolContext, key: str | None) -> str:  # noqa: ARG001 - older than the rule
    """What still blocks the work: the open findings and the last validation verdict."""
    report = await latest_artifact(ctx, kinds.VALIDATION_REPORT)
    lines: list[str] = []
    if report is not None:
        content = report.content
        verdict = content.get("status")
        iteration = content.get("iteration")
        lines.append(f"the last validation report (iteration {iteration}): {verdict}")
    rules = _open_rules()
    issues = await project_artifact_reads(ctx.session).recently_changed_items(
        ctx.project.id, limit=ctx.limits.assistant_read_max_scanned_issues, kinds=rules.keys()
    )
    opened = [item for item in issues if _is_open(item, rules)]
    opened = opened[: ctx.limits.assistant_read_max_issues]
    if not opened:
        lines.append("nothing is open")
        return truncate("\n".join(lines), ctx.limits.assistant_read_max_chars)
    lines.append(f"{len(opened)} open:")
    for item in opened:
        ctx.reads.note_item(item)
        severity = item.content.get("severity")
        title = title_of(item.content, ctx.limits.assistant_read_max_title_chars)
        lines.append(f"- {item.key} ({item.kind}, {severity or 'no severity'}): {title}")
    return truncate("\n".join(lines), ctx.limits.assistant_read_max_chars)


def _traceability(ctx: ToolContext) -> Traceability:
    """The reads of the trace links over the session of the tool."""
    return build_traceability(ctx.session, latest_link_types)


async def trace_item(ctx: ToolContext, key: str | None) -> str:
    """Where an item came from and what was built from it, with the quotes of the links."""
    if key is None or not key.strip():
        return "No key was given. Name the item by its key, such as REQ-003."
    item = await _item_by_key(ctx, key.strip())
    if item is None:
        return f"This project has no item with the key {key.strip()}."
    ctx.reads.note_item(item)
    ctx.reads.subject = item_directory(ctx.session).title_of(item)
    trace = await _traceability(ctx).item_trace(
        item.id, direction="both", depth=ctx.limits.assistant_read_trace_depth
    )
    if not trace.links:
        return f"{item.key} has no trace link."
    by_id = {item.id: item for item in trace.items}
    quote_chars = ctx.limits.assistant_read_max_title_chars
    lines = [f"{len(trace.links)} links reach {len(trace.items)} items:"]
    for link in trace.links:
        source = by_id.get(link.source_item_id)
        target = by_id.get(link.target_item_id)
        left = source.key if source else "?"
        right = target.key if target else "?"
        names = f"{left} -{link.link_type}-> {right}"
        quote = (link.source_quote or link.target_quote or "")[:quote_chars]
        lines.append(f"- {names}" + (f' | "{quote}"' if quote else ""))
    return truncate("\n".join(lines), ctx.limits.assistant_read_max_chars)


async def step_info(ctx: ToolContext, key: str | None) -> str:  # noqa: RUF029 - every tool is awaited
    """What a step of the workflow does, from the definition of the workflow."""
    nodes = latest_definition().graph.nodes()
    if key is None or not key.strip():
        return "The steps are: " + ", ".join(sorted(nodes)) + "."
    name = key.strip()
    node = nodes.get(NodeId(name))
    if node is None:
        return f"There is no step called {name}. The steps are: " + ", ".join(sorted(nodes)) + "."
    ctx.reads.subject = str(node.get("label") or name)
    parts = [f"{name}: {node.get('label') or name}"]
    if node.get("stage"):
        parts.append(f"stage: {node['stage']}")
    if node.get("agent_role"):
        parts.append(f"agent role: {node['agent_role']}")
    return truncate("\n".join(parts), ctx.limits.assistant_read_max_chars)


async def run_settings(ctx: ToolContext, key: str | None) -> str:  # noqa: ARG001, RUF029 - no key to give, and every tool is awaited
    """The settings that the next run of the project would use: its limits and its reviews."""
    config = ctx.run_config
    cost = config.max_cost_usd
    reviews = [
        str(node["title"])
        for name, node in latest_definition().graph.checkpoint_nodes().items()
        if name in config.review_checkpoints
    ]
    lines = [
        f"- max steps in one run: {config.max_steps}",
        f"- cost limit in one run: {'none' if cost is None else f'{cost} US dollars'}",
        *[
            f"- {name.replace('_', ' ')}: {value}"
            for name, value in config.parameters.model_dump().items()
        ],
        f"- reviews that stop the run: {', '.join(reviews) or 'none'}",
    ]
    return "\n".join(lines)


async def project_overview(ctx: ToolContext, key: str | None) -> str:  # noqa: ARG001 - older than the rule
    """What the project is, what it holds and where its work stands."""
    counted = await project_artifact_reads(ctx.session).item_counts_by_kind(ctx.project.id)
    documents = await artifacts_of(ctx)
    lines = [
        f"name: {ctx.project.name or 'not named yet'}",
        f"language of the documents: {ctx.project.output_language}",
        f"documents: {len(documents)}",
    ]
    lines += [f"- {kind}: {count}" for kind, count in counted.items()] or ["nothing written yet"]
    return truncate("\n".join(lines), ctx.limits.assistant_read_max_chars)


async def coverage_gaps(ctx: ToolContext, key: str | None) -> str:  # noqa: ARG001 - no key to give
    """The items that lack a link they should have, or whose link is out of date, by reason."""
    reads = _traceability(ctx)
    coverage = coverage_view(await reads.coverage(ctx.project.id))
    shown = ctx.limits.assistant_read_max_gap_items
    lines: list[str] = []
    for gap in coverage.gaps:
        lines.append(f"{gap.title}: {len(gap.items)}")
        if not gap.items:
            continue
        lines.append(gap.description)
        lines.extend(
            f"- {item.key} ({item.kind}): {item.title[: ctx.limits.assistant_read_max_title_chars]}"
            for item in gap.items[:shown]
        )
        if len(gap.items) > shown:
            lines.append(f"(not shown: {len(gap.items) - shown} more)")
    return "\n".join(lines)


async def search_items(ctx: ToolContext, key: str | None) -> str:
    """The items of the project whose key, kind or words hold the text that was asked for."""
    if key is None or not key.strip():
        return "No text was given. Name a word or a phrase to look for in the items."
    wanted = key.strip().lower()
    recent = await project_artifact_reads(ctx.session).recently_changed_items(
        ctx.project.id, limit=ctx.limits.assistant_read_max_searched_items
    )
    found = [item for item in recent if wanted in _searched_text(item)][
        : ctx.limits.assistant_read_max_rows
    ]
    if not found:
        return f"No item of this project holds '{key.strip()}'."
    for item in found:
        ctx.reads.note_item(item)
    title_chars = ctx.limits.assistant_read_max_title_chars
    lines = [f"- {item.key} ({item.kind}): {title_of(item.content, title_chars)}" for item in found]
    return truncate("\n".join(lines), ctx.limits.assistant_read_max_chars)


def _searched_text(item: ItemEntry) -> str:
    """The key, the kind and the stored words of an item, in lower case, as a search reads them."""
    return f"{item.key} {item.kind} {json_bytes(item.content).decode('utf-8')}".lower()


# The tools whose key is words of the user, which the note of a read shows as they are.
_READS_WORDS = {"search_items", "look_up_term"}


class KeyArguments(BaseModel):
    """The one argument of a read that takes a key: what the read is about."""

    key: str | None = None


def _words_of_key(arguments: KeyArguments) -> Sequence[str]:
    return () if arguments.key is None else (arguments.key,)


def _tool(name: str, run: Callable[[ToolContext, str | None], Awaitable[str]]) -> Tool:
    """One tool that takes a key, with the words that the model reads for it and for its key."""
    words = _WORDS[name]
    key_meaning = words["arg"].format(guide_pages=page_list())
    arguments = create_model(
        name,
        __base__=KeyArguments,
        key=(str | None, Field(default=None, description=key_meaning)),
    )

    async def run_with_key(ctx: ToolContext, sent: KeyArguments) -> str:
        return await run(ctx, sent.key)

    return assistant_read_tool(
        name,
        words["description"],
        arguments,
        run_with_key,
        _words_of_key if name in _READS_WORDS else no_subjects,
    )


READ_TOOLS: tuple[Tool, ...] = tuple(
    _tool(name, run)
    for name, run in (
        ("project_overview", project_overview),
        ("list_documents", list_documents),
        ("search_items", search_items),
        ("run_settings", run_settings),
        ("read_item", read_item),
        ("read_document", read_document),
        ("latest_run", latest_run),
        ("open_issues", open_issues),
        ("trace_item", trace_item),
        ("coverage_gaps", coverage_gaps),
        ("look_up_term", look_up_term),
        ("read_guide", read_guide),
        ("step_info", step_info),
        ("budget_left", budget_left),
    )
)

_TOOLS = {tool.name: tool for tool in READ_TOOLS}


def known_tools() -> Mapping[str, Tool]:  # noqa: D103 - older than the rule
    return _TOOLS
