"""The name of an agent role. The workflow definition lists the roles; every other place only
names one, for example to choose the model that serves it."""

from __future__ import annotations

from typing import NewType

AgentRole = NewType("AgentRole", str)
