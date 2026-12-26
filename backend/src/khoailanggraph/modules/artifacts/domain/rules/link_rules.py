"""The rules of a link between two items and of the quotes on its sides. Each check returns its
failures as `Violation` rows; the link types of the definition come in keyed by type
(`link_types[type] = {...}`).
"""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.registry import (
    all_item_kinds,
    schema_dict,
)
from khoailanggraph.modules.artifacts.domain.content.schema_keys import WIDGET_KEY
from khoailanggraph.modules.artifacts.domain.errors import RuleName, Violation
from khoailanggraph.modules.artifacts.domain.kinds.links import (
    SECTION_KIND,
    SUPERSEDES,
    allowed_target_kinds,
)
from khoailanggraph.modules.artifacts.domain.rules.content_rules import lifecycle_fields
from khoailanggraph.shared.texts.plain_text import collapse_whitespace

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.artifacts.domain.kinds.links import LinkTypeRules, QuoteSide
    from khoailanggraph.shared.kernel.aggregate_ids import ItemId
    from khoailanggraph.shared.kernel.workflow_kinds import (
        ItemKind,
        LinkType,
    )


@dataclasses.dataclass(frozen=True, slots=True)
class LinkCandidate:
    """One link a save path wants to write, before the rules accept it."""

    link_type: LinkType
    source_id: ItemId
    source_kind: ItemKind
    target_id: ItemId
    target_kind: ItemKind


def _section_link_problem(link: LinkCandidate) -> str:
    """Why a link with a section is refused, and for a `supersedes` link what to do instead."""
    if link.link_type != SUPERSEDES:
        return "a section is never linked"
    fields = " or ".join(sorted(lifecycle_fields(SECTION_KIND)))
    return f"a section is never superseded: change its {fields} in place instead"


def check_link(
    link: LinkCandidate,
    *,
    link_types: Mapping[LinkType, LinkTypeRules],
) -> list[Violation]:
    """The per-link rules: no section endpoints, no self link, allowed pair."""
    violations: list[Violation] = []
    if SECTION_KIND in {link.source_kind, link.target_kind}:
        violations.append(Violation(RuleName.LINK_ENDPOINTS, _section_link_problem(link)))
    if link.source_id == link.target_id:
        violations.append(Violation(RuleName.NO_SELF_LINK, str(link.source_id)))
    if link.target_kind not in allowed_target_kinds(
        link.link_type, link.source_kind, link_types, all_item_kinds()
    ):
        violations.append(
            Violation(
                RuleName.LINK_TYPE,
                f"{link.source_kind} -> {link.target_kind} is not a pair of {link.link_type}",
            )
        )
    return violations


# A quote is one run of words of at most this many characters.
MAX_QUOTE_LENGTH = 300
_QUOTABLE_WIDGETS = frozenset({"text", "textarea"})


def quotable_texts(kind: ItemKind, content: Mapping[str, object]) -> list[str]:
    """The text of the `text` and `textarea` fields of an item: where a quote may be found."""
    fields = schema_dict(kind)["properties"]
    return [
        value
        for name, field in fields.items()
        if field.get(WIDGET_KEY) in _QUOTABLE_WIDGETS
        and isinstance(value := content.get(name), str)
    ]


def check_quote(  # noqa: PLR0913 - a side, its words, and the link type and item they belong to
    side: QuoteSide,
    quote: str,
    *,
    link_type: LinkType,
    link_type_rules: LinkTypeRules | None,
    kind: ItemKind,
    content: Mapping[str, object],
) -> list[Violation]:
    """The quote rules of one side of a link: the link type allows a quote on that side (a type
    that the definition does not have allows none), the quote
    is not empty and has at most 300 characters, and it is found word for word in one `text` or
    `textarea` field of the item it quotes, where a space and a line break count the same."""
    allowed = link_type_rules is not None and link_type_rules["quotes"][side]
    if not allowed:
        return [Violation(RuleName.QUOTE, f"{link_type} does not allow a quote of the {side}")]
    if not quote.strip():
        return [Violation(RuleName.QUOTE, f"the {side} quote of {link_type} is empty")]
    if len(quote) > MAX_QUOTE_LENGTH:
        return [
            Violation(RuleName.QUOTE, f"the {side} quote of {link_type} is over {MAX_QUOTE_LENGTH}")
        ]
    words = collapse_whitespace(quote)
    if not any(words in collapse_whitespace(text) for text in quotable_texts(kind, content)):
        return [
            Violation(
                RuleName.QUOTE,
                f"the {side} quote of {link_type} is not found word for word in the {kind}",
            )
        ]
    return []
