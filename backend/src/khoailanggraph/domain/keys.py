"""Item keys: the readable ids of artifact items (docs/DATA_SHAPE: identifiers).

A key is a prefix and a running number, unique inside one project and never
reused; the numbers come from the project key counters, which live in the
application, not here. The domain only owns the format.
"""

from __future__ import annotations

import re

# The key prefix of every item kind of workflow definition version 2. The
# prefix table itself belongs to the definition (worksheets may change it);
# this constant serves the version-2 keys the product writes today.
KEY_PREFIXES: dict[str, str] = {
    "section": "SEC",
    "source_document": "SRC",
    "stakeholder_observation": "OBS",
    "persona": "PER",
    "interview_message": "PER",  # <persona key>#<position>, see interview_message_key
    "raw_requirement": "RAW",
    "analyzed_requirement": "AR",
    "latent_need": "LN",
    "assumption": "ASM",
    "ambiguity_issue": "AMB",
    "conflict": "CONF",
    "spec_requirement": "REQ",
    # A backlog item is an epic (EP) or a user story (US).
    "backlog_item": "US",
    "validation_issue": "VAL",
}

# Epics and stories share one count.
BACKLOG_COUNTER = "backlog"
EPIC_PREFIX = "EP"
STORY_PREFIX = "US"

_PREFIXES = sorted({*KEY_PREFIXES.values(), EPIC_PREFIX, STORY_PREFIX})
_KEY_IN_TEXT = re.compile(rf"(?<![\w-])({'|'.join(_PREFIXES)})-(\d+)(?!\w)", re.IGNORECASE)


def key(prefix: str, number: int) -> str:
    """The readable key of one item: prefix, hyphen, zero-padded number."""
    return f"{prefix}-{number:03d}"


def keys_in(text: str) -> list[str]:
    """The item keys that a text names, each once, in their full form: `req-2` is `REQ-002`."""
    named = (key(m[1].upper(), int(m[2])) for m in _KEY_IN_TEXT.finditer(text))
    return list(dict.fromkeys(named))


def backlog_key(number: int, *, epic: bool) -> str:
    """The key of a backlog item by its type: EP for an epic, US for a story."""
    return key(EPIC_PREFIX if epic else STORY_PREFIX, number)


def interview_message_key(persona_key: str, position: int) -> str:
    """The key of one interview message: its persona's key, #, transcript position."""
    return f"{persona_key}#{position}"


def interview_message_position(message_key: str) -> int:
    """The transcript position that the key of an interview message names (`PER-001#12` is 12);
    0 for a key without one."""
    _, _, position = message_key.rpartition("#")
    return int(position) if position.isdigit() else 0
