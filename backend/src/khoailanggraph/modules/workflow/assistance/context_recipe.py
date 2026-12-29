"""What the assistant reads, section by section. The commands change only with the definition, and
the tools reach the model as tools rather than as a section; the head of the project rarely
changes in a thread, and the summary of the older messages only when it is made again; the newer
messages and the message change with each message. No section has a budget yet, so nothing is
shortened."""

from __future__ import annotations

from types import MappingProxyType

from khoailanggraph.modules.workflow.assistance.definition import ASSISTANT_ROLE
from khoailanggraph.shared.agents.context import Recipe, SectionRule, Stability

_FIXED = SectionRule(Stability.FIXED)
_SLOW = SectionRule(Stability.SLOW)
_STEP = SectionRule(Stability.STEP)

ASSISTANT = Recipe(
    ASSISTANT_ROLE,
    MappingProxyType(
        {
            "output_language": _FIXED,
            "max_reads": _FIXED,
            "commands": _FIXED,
            "project": _SLOW,
            "history_summary": _SLOW,
            "history": _STEP,
            "message": _STEP,
        }
    ),
)
