"""The name of a stage of a workflow. The workflow definition lists the stages; every other place
only names one."""

from __future__ import annotations

from typing import NewType

StageName = NewType("StageName", str)
