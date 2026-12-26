"""How much of the project the assistant reads to answer one message."""

from __future__ import annotations

from typing import Annotated

from pydantic import PositiveInt

from khoailanggraph.shared.settings.config_file import InFile
from khoailanggraph.shared.settings.env import EnvSettings


class AssistantSettings(EnvSettings):
    """The limits of one read, whose text goes into the prompt of the next step, and of what an
    answer refers to."""

    assistant_read_max_chars: Annotated[PositiveInt, InFile("assistant.reads.max_chars")]
    assistant_read_max_title_chars: Annotated[
        PositiveInt, InFile("assistant.reads.max_title_chars")
    ]
    assistant_read_max_rows: Annotated[PositiveInt, InFile("assistant.reads.max_rows")]
    assistant_read_max_scanned_documents: Annotated[
        PositiveInt, InFile("assistant.reads.max_scanned_documents")
    ]
    assistant_read_max_issues: Annotated[PositiveInt, InFile("assistant.reads.max_issues")]
    assistant_read_max_scanned_issues: Annotated[
        PositiveInt, InFile("assistant.reads.max_scanned_issues")
    ]
    assistant_read_max_gap_items: Annotated[PositiveInt, InFile("assistant.reads.max_gap_items")]
    assistant_read_max_searched_items: Annotated[
        PositiveInt, InFile("assistant.reads.max_searched_items")
    ]
    assistant_read_trace_depth: Annotated[PositiveInt, InFile("assistant.reads.trace_depth")]
    # How many documents and how many items one answer may point at: the ones read first.
    assistant_max_references: Annotated[PositiveInt, InFile("assistant.max_references")]
    # One item that is read whole.
    assistant_item_max_chars: Annotated[PositiveInt, InFile("assistant.reads.item.max_chars")]
    assistant_item_max_field_chars: Annotated[
        PositiveInt, InFile("assistant.reads.item.max_field_chars")
    ]
    # One document: its own fields, then the list of its items.
    assistant_document_max_content_chars: Annotated[
        PositiveInt, InFile("assistant.reads.document.max_content_chars")
    ]
    assistant_document_max_outline_chars: Annotated[
        PositiveInt, InFile("assistant.reads.document.max_outline_chars")
    ]
