"""What the assistant reads, section by section (docs/architecture/agent-harness/
04-context-design.md section 6). The tools and the commands change only with the definition; the
head of the project rarely changes in a thread; the history and the message change with each
message. No section has a budget yet, so nothing is shortened."""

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
            "tools": _FIXED,
            "commands": _FIXED,
            "project": _SLOW,
            "history": _STEP,
            "message": _STEP,
        }
    ),
)
