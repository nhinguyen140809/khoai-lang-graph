"""Where a message goes, and the reads that the model may ask for before it decides."""

from __future__ import annotations

from enum import StrEnum


class DecisionKind(StrEnum):
    """Where a message goes."""

    # It changes the requirements work, so the workflow takes it.
    WORKFLOW = "workflow"
    # It is about the app or the project, and is answered.
    GENERAL = "general"
    # It asks for something that the app does not do, and is refused with the reason.
    OUT_OF_SCOPE = "out_of_scope"


# Closed, so a name that the model invents fails at validation rather than reaching a lookup at run
# time. The docstring below is the description that the model reads in the schema of its answer.
class ToolName(StrEnum):
    """A read that you may ask for before you answer."""

    PROJECT_OVERVIEW = "project_overview"
    LIST_DOCUMENTS = "list_documents"
    SEARCH_ITEMS = "search_items"
    RUN_SETTINGS = "run_settings"
    READ_ITEM = "read_item"
    READ_DOCUMENT = "read_document"
    LATEST_RUN = "latest_run"
    OPEN_ISSUES = "open_issues"
    TRACE_ITEM = "trace_item"
    COVERAGE_GAPS = "coverage_gaps"
    LOOK_UP_TERM = "look_up_term"
    READ_GUIDE = "read_guide"
    STEP_INFO = "step_info"
    BUDGET_LEFT = "budget_left"
