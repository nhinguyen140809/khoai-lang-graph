"""Builds what a model reads: each section within its budget, and a record of what was left out.

The caller says which sections there are, how each is written and what happens to one that is too
long. Every word that the model reads comes from the caller.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, replace
from enum import IntEnum
from itertools import pairwise
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.shared.files.prompt_files import PLACEHOLDER
from khoailanggraph.shared.observability.tracing import current_span
from khoailanggraph.shared.texts.plain_text import ELLIPSIS, truncate
from khoailanggraph.shared.types.errors import AppError, ErrorCode

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from khoailanggraph.shared.agents.tokens import TokenEstimator

SEPARATOR = "\n"
# What a section of a prompt says when there is nothing to give it, so that its tag is never empty.
EMPTY_INPUT = "(none)"


class Stability(IntEnum):
    """How often a section changes, from the least to the most often. A provider reuses the start
    of a request that stays the same, so what changes less comes first."""

    FIXED = 1
    SLOW = 2
    STEP = 3
    TURN = 4


@dataclass(frozen=True)
class SectionChunk:
    """A chunk of a section that is kept or left out as a whole. `key` names what it was written
    from, when that has a name, and `title` what that is called, for a list of what there is."""

    text: str
    key: str | None = None
    title: str | None = None


@dataclass(frozen=True)
class Fitted:
    """The text of a section that was too long, the chunks that are still in it, and how many are
    not. `is_cut` says that a chunk of it is not whole."""

    text: str
    kept: Sequence[SectionChunk]
    left_out: int
    is_cut: bool = False


class Overflow(Protocol):
    """What to do with the chunks of a section that take more than its budget."""

    def fit(
        self, chunks: Sequence[SectionChunk], budget: int, estimator: TokenEstimator
    ) -> Fitted | None:
        """The section within `budget` tokens, or None when it cannot be made to fit."""
        ...


class RefuseOverflow(Overflow):
    """For a section that the model cannot do without: the step stops instead."""

    def fit(  # noqa: PLR6301 - the shape of an overflow
        self,
        chunks: Sequence[SectionChunk],  # noqa: ARG002 - the shape of an overflow
        budget: int,  # noqa: ARG002 - the shape of an overflow
        estimator: TokenEstimator,  # noqa: ARG002 - the shape of an overflow
    ) -> Fitted | None:
        """Nothing fits."""
        return None


@dataclass(frozen=True)
class LatestOverflow(Overflow):
    """Keeps the last chunks, for a section whose newest chunk matters most. `notice` writes the
    line above them that says how many earlier chunks are left out."""

    notice: Callable[[int], str]

    def fit(
        self, chunks: Sequence[SectionChunk], budget: int, estimator: TokenEstimator
    ) -> Fitted | None:
        """As many of the last chunks as fit below the notice. When not even the last one does, its
        beginning is kept."""
        room = estimator.chars_in(budget)
        length = len(_joined([chunk.text for chunk in chunks]))
        for left_out in range(1, len(chunks)):
            length -= len(chunks[left_out - 1].text) + len(SEPARATOR)
            notice = self.notice(left_out)
            if len(notice) + len(SEPARATOR) + length <= room:
                kept = chunks[left_out:]
                text = _joined([notice, *(chunk.text for chunk in kept)])
                return Fitted(text, kept, left_out)
        return self._start_of_last(chunks, room)

    def _start_of_last(self, chunks: Sequence[SectionChunk], room: int) -> Fitted | None:
        left_out, last = len(chunks) - 1, chunks[-1]
        above = self.notice(left_out) + SEPARATOR if left_out else ""
        left = room - len(above) - len(ELLIPSIS)
        if left <= 0:
            return None
        return Fitted(above + truncate(last.text, left), [last], left_out, is_cut=True)


@dataclass(frozen=True)
class IndexOverflow(Overflow):
    """Replaces the chunks by a list of what there is, for a reader that has a tool to open each of
    them. `index` writes the list."""

    index: Callable[[Sequence[SectionChunk]], str]

    def fit(
        self, chunks: Sequence[SectionChunk], budget: int, estimator: TokenEstimator
    ) -> Fitted | None:
        """The list, unless it is too long as well."""
        text = self.index(chunks)
        return Fitted(text, [], len(chunks)) if estimator.tokens_in(text) <= budget else None


@dataclass(frozen=True)
class Section:
    """One section of what the model reads. A section without a budget is never shortened."""

    name: str
    stability: Stability
    chunks: Sequence[SectionChunk]
    budget_tokens: int | None = None
    overflow: Overflow = field(default_factory=RefuseOverflow)


@dataclass(frozen=True)
class SectionRule:
    """How a recipe writes one of its sections: how often it changes, and how long it may be."""

    stability: Stability
    budget_tokens: int | None = None
    overflow: Overflow = field(default_factory=RefuseOverflow)


@dataclass(frozen=True)
class SectionLimit:
    """How long a section may be, and what to do with the chunks that take more."""

    budget_tokens: int
    overflow: Overflow

    def __post_init__(self) -> None:
        if self.budget_tokens <= 0:
            msg = "the budget of a section is above 0 tokens"
            raise ValueError(msg)


# The text of a section as one chunk, or its chunks in the order they are read.
type SectionText = str | Sequence[SectionChunk]


@dataclass(frozen=True)
class Recipe:
    """The sections that one reader is given, by name. The reader is given nothing else, and
    `withheld` names what it must never be given, so that a recipe that takes one of them fails at
    once instead of a reader seeing it."""

    name: str
    sections: Mapping[str, SectionRule]
    withheld: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if given := sorted(self.withheld & set(self.sections)):
            msg = f"the recipe '{self.name}' takes {given}, which its reader must never be given"
            raise ValueError(msg)

    def limited(self, limits: Mapping[str, SectionLimit]) -> Recipe:
        """The recipe with the budget and the overflow of each section that `limits` names;
        `ValueError` for a name that is not one of its sections."""
        if unknown := sorted(set(limits) - set(self.sections)):
            msg = f"the recipe '{self.name}' has no section {unknown}"
            raise ValueError(msg)
        sections = {name: _limited(rule, limits.get(name)) for name, rule in self.sections.items()}
        return replace(self, sections=sections)

    def sections_of(self, texts: Mapping[str, SectionText]) -> list[Section]:
        """One section for each text: a string is one chunk. `ValueError` when the texts are not
        for the sections of the recipe, so that a reader is given neither more nor less than it
        names."""
        problems = [
            f"{problem} {sorted(names)}"
            for problem, names in (
                ("takes no", set(texts) - set(self.sections)),
                ("lacks", set(self.sections) - set(texts)),
            )
            if names
        ]
        if problems:
            msg = f"the recipe '{self.name}' " + " and ".join(problems)
            raise ValueError(msg)
        return [
            Section(name, rule.stability, _chunks(texts[name]), rule.budget_tokens, rule.overflow)
            for name, rule in self.sections.items()
        ]


@dataclass(frozen=True)
class SectionRecord:
    """What became of a section: its size and the keys that the model can read in it."""

    name: str
    stability: Stability
    tokens: int
    source_keys: tuple[str, ...]
    left_out: int
    is_cut: bool


@dataclass(frozen=True)
class BuiltContext:
    """The text of each section by its name, what changes least first, and the records in the same
    order."""

    texts: Mapping[str, str]
    records: Sequence[SectionRecord]

    @property
    def tokens(self) -> int:
        """The estimated size of all sections together."""
        return sum(record.tokens for record in self.records)

    def last_section_of(self, stability: Stability) -> str | None:
        """The name of the last section that changes as often as `stability`; None without one.
        The request is the same from call to call up to the end of the last `SLOW` section."""
        names = [record.name for record in self.records if record.stability is stability]
        return names[-1] if names else None

    def check_order(self, template: str) -> None:
        """Raise `ValueError` when the template places a section before one that changes less
        often: the start of the request would then differ from call to call and not be reused."""
        stability = {record.name: record.stability for record in self.records}
        placed = [name for name in PLACEHOLDER.findall(template) if name in stability]
        for earlier, later in pairwise(placed):
            if stability[earlier] > stability[later]:
                msg = (
                    f"the template places '{earlier}' ({stability[earlier].name}) before "
                    f"'{later}' ({stability[later].name}), which changes less often"
                )
                raise ValueError(msg)


class ContextOverflowError(AppError):
    """`context_overflow`: a section takes more than its budget and may not be shortened."""

    def __init__(self, section: str, tokens: int, budget: int) -> None:
        super().__init__(
            ErrorCode.CONTEXT_OVERFLOW,
            f"the section '{section}' takes about {tokens} tokens of the {budget} it may take",
        )


class ContextBuilder:
    """Writes the sections of a request, each within its budget."""

    def __init__(self, estimator: TokenEstimator) -> None:
        self._estimator = estimator

    def build(self, sections: Sequence[Section], name: str | None = None) -> BuiltContext:
        """Write every section. Sections that change as often keep the order they are given in.
        The span that is open gets a `context` event with the record of each section, under
        `name` when it is given."""
        texts: dict[str, str] = {}
        records: list[SectionRecord] = []
        for section in sorted(sections, key=lambda section: section.stability):
            if section.name in texts:
                msg = f"two sections have the name '{section.name}'"
                raise ValueError(msg)
            fitted = self._fitted(section)
            texts[section.name] = fitted.text
            records.append(
                SectionRecord(
                    name=section.name,
                    stability=section.stability,
                    tokens=self._estimator.tokens_in(fitted.text),
                    source_keys=tuple(chunk.key for chunk in fitted.kept if chunk.key is not None),
                    left_out=fitted.left_out,
                    is_cut=fitted.is_cut,
                )
            )
        built = BuiltContext(texts, records)
        _trace(built, name)
        return built

    def _fitted(self, section: Section) -> Fitted:
        chunks = section.chunks
        whole = _joined([chunk.text for chunk in chunks])
        tokens, budget = self._estimator.tokens_in(whole), section.budget_tokens
        if budget is None or tokens <= budget:
            return Fitted(whole, chunks, left_out=0)
        fitted = section.overflow.fit(chunks, budget, self._estimator)
        if fitted is None:
            raise ContextOverflowError(section.name, tokens, budget)
        return fitted


def _trace(built: BuiltContext, name: str | None) -> None:
    """What the reader was given, as an event of the open span."""
    if (span := current_span()) is None:
        return
    records = [{**asdict(record), "stability": record.stability.name} for record in built.records]
    attributes = {
        "khoai.context.name": name,
        "khoai.context.tokens": built.tokens,
        "khoai.context.truncated": any(
            record.left_out or record.is_cut for record in built.records
        ),
        "khoai.context.sections": json.dumps(records),
    }
    span.add_event("context", attributes, {})


def _limited(rule: SectionRule, limit: SectionLimit | None) -> SectionRule:
    if limit is None:
        return rule
    return replace(rule, budget_tokens=limit.budget_tokens, overflow=limit.overflow)


def _chunks(text: SectionText) -> Sequence[SectionChunk]:
    """The chunks of a text; an empty list is one empty chunk, as an empty string is."""
    if isinstance(text, str):
        return [SectionChunk(text)]
    return text or [SectionChunk("")]


def _joined(texts: Sequence[str]) -> str:
    return SEPARATOR.join(texts)
