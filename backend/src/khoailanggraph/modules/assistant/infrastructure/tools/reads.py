"""The reads the assistant may make, and nothing else.

Each one answers one kind of question about the project in a few lines: what an item says, what a
document holds, how the last run ended, what is still open, where an item came from, which items
lack a link, what a term means, how the app is used, what a step does, and what is left of the
month's budget. The answer is capped, because it goes back into the prompt of the next round.
"""

from __future__ import annotations

from importlib import resources
from typing import TYPE_CHECKING

from sqlalchemy import func, select
from yaml import safe_load

from khoailanggraph.modules import trace_links
from khoailanggraph.modules.artifacts import (
    AssumptionValidationStatus,
    IssueStatus,
    ValidationIssueStatus,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow
from khoailanggraph.modules.artifacts.infrastructure.views import item_title
from khoailanggraph.modules.workflow import (
    CheckpointPurpose,
    NodeId,
    checkpoint_purpose,
    kinds,
    latest_definition,
    latest_link_types,
)
from khoailanggraph.shared.database.json_bytes import read_object
from khoailanggraph.shared.text import truncate

from .documents import artifacts_of, latest_artifact, list_documents, read_document
from .guide import page_list, read_guide
from .registry import Tool, ToolContext
from .runs import budget_left, latest_run
from .terms import look_up_term
from .text import fields_of, fit, title_of

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

# The kinds of item that say something is still open, and the field that says whether it is.
ISSUE_KINDS = ("validation_issue", "conflict", "ambiguity_issue", "assumption")
_OPEN_STATUS = {IssueStatus.OPEN, ValidationIssueStatus.OPEN, AssumptionValidationStatus.UNVERIFIED}

# The words of each tool live beside its code, as the words of a prompt do; the limits they name are
# filled in from the settings, so the words never disagree with what a tool returns.
_WORDS: dict[str, dict[str, str]] = safe_load(
    (resources.files(__package__) / "reads.yaml").read_text(encoding="utf-8")
)


async def _item_by_key(ctx: ToolContext, key: str) -> ArtifactItemRow | None:
    return await ctx.session.scalar(
        select(ArtifactItemRow)
        .where(
            ArtifactItemRow.project_id == ctx.project.id,
            ArtifactItemRow.key == key,
            ArtifactItemRow.deleted_at.is_(None),
        )
        .order_by(ArtifactItemRow.updated_at.desc())
        .limit(1)
    )


async def read_item(ctx: ToolContext, key: str | None) -> str:
    """One item by its key: what it says, in its own fields."""
    if key is None or not key.strip():
        return "No key was given. Name the item by its key, such as REQ-003 or PER-001."
    row = await _item_by_key(ctx, key.strip())
    if row is None:
        return f"This project has no item with the key {key.strip()}."
    ctx.reads.note_item(row)
    ctx.reads.subject = item_title(row)
    content = read_object(row.content_json)
    head = f"{row.key} ({row.kind}), id {row.id}, version {row.version}, {row.review_status}"
    return fit(
        head,
        fields_of(content, ctx.limits.assistant_item_max_field_chars),
        ctx.limits.assistant_item_max_chars,
    )


def _is_open(row: ArtifactItemRow) -> bool:
    content = read_object(row.content_json)
    status = content.get("status", content.get("validation_status"))
    return isinstance(status, str) and status in _OPEN_STATUS


async def open_issues(ctx: ToolContext, key: str | None) -> str:  # noqa: ARG001 - older than the rule
    """What still blocks the work: the open findings and the last validation verdict."""
    report = await latest_artifact(ctx, kinds.VALIDATION_REPORT)
    lines: list[str] = []
    if report is not None:
        content = read_object(report.content_json)
        verdict = content.get("status")
        iteration = content.get("iteration")
        lines.append(f"the last validation report (iteration {iteration}): {verdict}")
    rows = (
        await ctx.session.scalars(
            select(ArtifactItemRow)
            .where(
                ArtifactItemRow.project_id == ctx.project.id,
                ArtifactItemRow.kind.in_(ISSUE_KINDS),
                ArtifactItemRow.deleted_at.is_(None),
            )
            .order_by(ArtifactItemRow.updated_at.desc())
            .limit(ctx.limits.assistant_read_max_scanned_issues)
        )
    ).all()
    opened = [row for row in rows if _is_open(row)][: ctx.limits.assistant_read_max_issues]
    if not opened:
        lines.append("nothing is open")
        return truncate("\n".join(lines), ctx.limits.assistant_read_max_chars)
    lines.append(f"{len(opened)} open:")
    for row in opened:
        ctx.reads.note_item(row)
        content = read_object(row.content_json)
        severity = content.get("severity")
        title = title_of(content, ctx.limits.assistant_read_max_title_chars)
        lines.append(f"- {row.key} ({row.kind}, {severity or 'no severity'}): {title}")
    return truncate("\n".join(lines), ctx.limits.assistant_read_max_chars)


def _traceability(ctx: ToolContext) -> trace_links.Traceability:
    """The reads of the trace links over the session of the tool."""
    return trace_links.build_traceability(ctx.session, latest_link_types)


async def trace_item(ctx: ToolContext, key: str | None) -> str:
    """Where an item came from and what was built from it, with the quotes of the links."""
    if key is None or not key.strip():
        return "No key was given. Name the item by its key, such as REQ-003."
    row = await _item_by_key(ctx, key.strip())
    if row is None:
        return f"This project has no item with the key {key.strip()}."
    ctx.reads.note_item(row)
    ctx.reads.subject = item_title(row)
    trace = await _traceability(ctx).item_trace(
        row.id, direction="both", depth=ctx.limits.assistant_read_trace_depth
    )
    if not trace.links:
        return f"{row.key} has no trace link."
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
    if node.get("purpose"):
        parts.append(str(node["purpose"]))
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
        if checkpoint_purpose(node) is CheckpointPurpose.REVIEW
        and name in config.review_checkpoints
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
    counted = (
        await ctx.session.execute(
            select(ArtifactItemRow.kind, func.count())
            .where(
                ArtifactItemRow.project_id == ctx.project.id,
                ArtifactItemRow.deleted_at.is_(None),
            )
            .group_by(ArtifactItemRow.kind)
        )
    ).all()
    documents = await artifacts_of(ctx)
    lines = [
        f"name: {ctx.project.name or 'not named yet'}",
        f"language of the documents: {ctx.project.output_language}",
        f"documents: {len(documents)}",
    ]
    lines += [f"- {kind}: {int(count)}" for kind, count in counted] or ["nothing written yet"]
    return truncate("\n".join(lines), ctx.limits.assistant_read_max_chars)


async def coverage_gaps(ctx: ToolContext, key: str | None) -> str:  # noqa: ARG001 - no key to give
    """The items that lack a link they should have, or whose link is out of date, by reason."""
    reads = _traceability(ctx)
    coverage = trace_links.coverage_view(await reads.coverage(ctx.project.id))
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
    rows = (
        await ctx.session.scalars(
            select(ArtifactItemRow)
            .where(
                ArtifactItemRow.project_id == ctx.project.id,
                ArtifactItemRow.deleted_at.is_(None),
            )
            .order_by(ArtifactItemRow.updated_at.desc())
            .limit(ctx.limits.assistant_read_max_searched_items)
        )
    ).all()
    found = [
        row
        for row in rows
        if wanted in f"{row.key} {row.kind} {(row.content_json or b'').decode('utf-8')}".lower()
    ][: ctx.limits.assistant_read_max_rows]
    if not found:
        return f"No item of this project holds '{key.strip()}'."
    for row in found:
        ctx.reads.note_item(row)
    title_chars = ctx.limits.assistant_read_max_title_chars
    lines = [
        f"- {row.key} ({row.kind}): {title_of(read_object(row.content_json), title_chars)}"
        for row in found
    ]
    return truncate("\n".join(lines), ctx.limits.assistant_read_max_chars)


# The tools whose key is words of the user, which the note of a read shows as they are.
_READS_WORDS = {"search_items", "look_up_term"}


def _tool(name: str, run: Callable[[ToolContext, str | None], Awaitable[str]]) -> Tool:
    """One tool, with the words that the model reads for it."""
    words = _WORDS[name]
    return Tool(
        name=name,
        description=words["description"],
        arg=words["arg"].format(guide_pages=page_list()),
        run=run,
        key_is_words=name in _READS_WORDS,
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
