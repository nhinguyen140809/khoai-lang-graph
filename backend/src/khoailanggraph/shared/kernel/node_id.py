"""The id of a node of a workflow graph. The workflow definition lists the nodes; every other place
only names one."""

from __future__ import annotations

from typing import NewType

NodeId = NewType("NodeId", str)
