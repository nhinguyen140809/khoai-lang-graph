"""How far the agents go on their own, and how much they read and write."""

from __future__ import annotations

from typing import Annotated

from pydantic import PositiveInt

from khoailanggraph.shared.settings.config_file import InFile
from khoailanggraph.shared.settings.env import EnvSettings


class AgentSettings(EnvSettings):
    """The limits of the agents of a run."""

    # The short notes to the user that are taken from one answer of a model: the first ones.
    max_notes_per_answer: Annotated[PositiveInt, InFile("agents.max_notes_per_answer")]
    # The search for documents: how often the agent may call its tool, and what it is shown of
    # the pages that one search found. All of them are kept.
    corpus_search_max_rounds: Annotated[PositiveInt, InFile("agents.corpus_search.max_rounds")]
    corpus_search_max_searches: Annotated[PositiveInt, InFile("agents.corpus_search.max_searches")]
    corpus_search_max_shown_pages: Annotated[
        PositiveInt, InFile("agents.corpus_search.max_shown_pages")
    ]
    corpus_search_max_snippet_chars: Annotated[
        PositiveInt, InFile("agents.corpus_search.max_snippet_chars")
    ]
    # Saying who speaks in a page: how much of it the model reads, and the fewest words that count
    # as a quote of it.
    page_grading_max_page_chars: Annotated[
        PositiveInt, InFile("agents.page_grading.max_page_chars")
    ]
    page_grading_min_quote_words: Annotated[
        PositiveInt, InFile("agents.page_grading.min_quote_words")
    ]
    # A persona in an interview: what it knows from the research, and its answer.
    persona_max_knowledge_lines: Annotated[
        PositiveInt, InFile("agents.persona.max_knowledge_lines")
    ]
    persona_max_knowledge_chars: Annotated[
        PositiveInt, InFile("agents.persona.max_knowledge_chars")
    ]
    persona_max_answer_chars: Annotated[PositiveInt, InFile("agents.persona.max_answer_chars")]
    # The tools that read the entries, the interviews and the research documents: the items of one
    # read by key or one page of a list, the matches of one search and the words around the match
    # of an item, and the characters of one page of a document.
    read_tools_max_keys: Annotated[PositiveInt, InFile("agents.read_tools.max_keys")]
    read_tools_max_matches: Annotated[PositiveInt, InFile("agents.read_tools.max_matches")]
    read_tools_max_excerpt_chars: Annotated[
        PositiveInt, InFile("agents.read_tools.max_excerpt_chars")
    ]
    # The tools that write the items of a document: the items of one call.
    write_tools_max_items: Annotated[PositiveInt, InFile("agents.write_tools.max_items")]
    read_tools_max_chars: Annotated[PositiveInt, InFile("agents.read_tools.max_chars")]

    def tool_description_values(self) -> dict[str, str]:
        """The value of each placeholder of the tool descriptions. A placeholder is the name of a
        field, so a new limit needs no other change to be named in a description."""
        return {name: str(value) for name, value in self.model_dump().items()}
