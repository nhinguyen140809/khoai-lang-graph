"""Taking a requirement out of the specification.

The engineer proposes a withdrawal; the code accepts it only with a ground it can check: words
that the user wrote or picked in this run, or an issue of the validation that flags the
requirement while another one already says all of it (the two are merged). A requirement the user
took out leaves its line in `out_of_scope`, which is how the document, the next pass of the engineer
and the validator know that it is missing on purpose.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from khoailanggraph.agents.requirements_engineering import review

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping, Sequence

    from khoailanggraph.agents.requirements_engineering.ports import ArtifactSink, ItemRecord

# Fewer characters than this say too little to be the words that ask for a withdrawal.
MIN_QUOTE = 6


@dataclass(frozen=True)
class Withdrawal:
    """One accepted withdrawal."""

    key: str
    item_id: str
    title: str
    reason: str
    # The standing requirement that already says all of it, when the two are merged.
    covered_by: str | None


def _normal(text: str) -> str:
    return " ".join(text.split()).casefold()


def words_of_the_user(
    outcomes: Iterable[Mapping[str, Any]], instructions: Iterable[str]
) -> list[str]:
    """What the user themselves said in the run: what they wrote at a review, what they picked or
    wrote to answer a question, and what their messages asked for.

    The question belongs to the agent, so only what stands after it counts: a quote of the question
    would let the agent justify a withdrawal with its own words. An answer the run took by itself
    is nobody's."""
    texts = list(instructions)
    for outcome in outcomes:
        if outcome.get("automatic"):
            continue
        written, _, answers = str(outcome.get("feedback") or "").partition(review.ANSWERS_HEADING)
        texts.append(written)
        for line in answers.splitlines():
            _question, mark, answer = line.rpartition("?")
            if mark:
                texts.append(answer)
    return [said for said in map(_normal, texts) if said]


def _quoted(quote: str | None, said: Sequence[str]) -> bool:
    wanted = _normal(quote or "").strip("\"'.")
    return len(wanted) >= MIN_QUOTE and any(wanted in text for text in said)


def judge(
    proposed: Sequence[Any],
    *,
    live: Mapping[str, Mapping[str, Any]],
    written: Collection[str],
    flagged: Collection[str],
    said: Sequence[str],
) -> tuple[list[Withdrawal], list[tuple[str, str]]]:
    """The proposed withdrawals that have a ground, and the others with why they have none.

    `live` holds the standing requirements by key, `written` the keys that this pass writes again
    or replaces, `flagged` the keys that an open issue of the validation flags when this pass is its
    rework, and `said` the words of the user."""
    proposed_keys = {str(entry.requirement) for entry in proposed}
    accepted: dict[str, Withdrawal] = {}
    refused: list[tuple[str, str]] = []
    for entry in proposed:
        key = str(entry.requirement)
        item = live.get(key)
        if item is None:
            refused.append((key, "no standing requirement has that key"))
            continue
        if key in written:
            refused.append((key, "the same pass writes it again or replaces it"))
            continue
        covered = str(entry.covered_by or "")
        if covered not in live or covered in proposed_keys:
            covered = ""
        asked = _quoted(entry.asked_by_user, said)
        if not asked and not (covered and key in flagged):
            refused.append(
                (
                    key,
                    "it quotes no words of the user that ask for it, and it is not an item the "
                    "validation flags that another requirement already says",
                )
            )
            continue
        accepted[key] = Withdrawal(
            key=key,
            item_id=str(item["item_id"]),
            title=_title(item),
            reason=" ".join(str(entry.reason).split()),
            covered_by=covered or None,
        )
    return list(accepted.values()), refused


def _title(item: Mapping[str, Any]) -> str:
    content = item.get("content") or {}
    return " ".join(str(content.get("title") or item.get("key")).split())


def recorded(items: Sequence[ItemRecord], out_of_scope: Sequence[object]) -> dict[str, str]:
    """The requirements that were taken out earlier, by key, with the line of `out_of_scope` that
    says why: the replaced items that nothing replaced and that the specification still names as
    left out."""
    replaced = {
        str(target)
        for item in items
        for link in item["links"]
        if link["link_type"] == "supersedes"
        for target in link["targets"]
    }
    lines = [str(line) for line in out_of_scope]
    found: dict[str, str] = {}
    for item in items:
        key = str(item["key"])
        if item["review_status"] != "superseded" or key in replaced:
            continue
        opening = _normal(f"{_title(item)}:")
        line = next((line for line in lines if _normal(line).startswith(opening)), None)
        if line is not None:
            found[key] = line
    return found


def out_of_scope_with(
    drafted: Sequence[str],
    kept: Iterable[str],
    withdrawals: Sequence[Withdrawal],
    standing_titles: Iterable[str],
) -> list[str]:
    """`out_of_scope` of this pass: what the engineer wrote, the lines of the earlier
    withdrawals, which a pass that writes the frame again would lose, and one line for each
    requirement that is left out now. A requirement that stands again loses its line."""
    added = [f"{entry.title}: {entry.reason}" for entry in withdrawals if not entry.covered_by]
    openings = [_normal(f"{title}:") for title in standing_titles]
    lines: list[str] = []
    for line in [*drafted, *kept, *added]:
        said = _normal(line)
        if line in lines or any(said.startswith(opening) for opening in openings):
            continue
        # One line for each requirement: what the engineer wrote for it already stands.
        subject = said.split(":", 1)[0]
        if line not in drafted and any(_normal(other).startswith(f"{subject}:") for other in lines):
            continue
        lines.append(line)
    return lines


def take_out_of_backlog(
    sink: ArtifactSink,
    backlog_items: Sequence[ItemRecord],
    gone: Mapping[str, str],
    standing: Collection[str],
) -> list[str]:
    """Take the withdrawn requirements (`gone`, key to item id) out of the backlog: their links
    go, and a story or an epic that implements no standing requirement any more goes with them.
    The titles of what went."""
    retired: dict[str, str] = {}
    titles: list[str] = []
    for item in backlog_items:
        targets = {
            str(target)
            for link in item["links"]
            if link["link_type"] == "derived_from"
            for target in link["targets"]
        }
        lost = targets & gone.keys()
        if not lost:
            continue
        for key in sorted(lost):
            sink.remove_link(
                source_id=str(item["item_id"]), target_id=gone[key], link_type="derived_from"
            )
        if not targets & set(standing):
            sink.mark_item_superseded(str(item["item_id"]))
            retired[str(item["key"])] = str(item["item_id"])
            titles.append(_title(item))
    drop_dependencies(sink, backlog_items, retired)
    return titles


def drop_dependencies(
    sink: ArtifactSink, items: Sequence[ItemRecord], gone: Mapping[str, str]
) -> None:
    """Nothing depends on what was taken out."""
    for item in items:
        if str(item["key"]) in gone:
            continue
        for link in item["links"]:
            if link["link_type"] != "depends_on":
                continue
            for key in sorted({str(target) for target in link["targets"]} & gone.keys()):
                sink.remove_link(
                    source_id=str(item["item_id"]), target_id=gone[key], link_type="depends_on"
                )


__all__ = [
    "MIN_QUOTE",
    "Withdrawal",
    "drop_dependencies",
    "judge",
    "out_of_scope_with",
    "recorded",
    "take_out_of_backlog",
    "words_of_the_user",
]
