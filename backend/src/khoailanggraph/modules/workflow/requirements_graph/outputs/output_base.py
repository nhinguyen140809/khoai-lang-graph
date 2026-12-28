"""What every structured output of an agent is built on: the base model, the report and the notes
to the user, and the short name of an item."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field

from khoailanggraph.modules.workflow.application.notes import fit_note
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition,
)
from khoailanggraph.shared.agents.middleware.narration import LoopNoteKind
from khoailanggraph.shared.kernel.step_recap import AgentNoteKind

# The short name of an item, as the content schemas describe it: shown in lists and links.
ItemTitle = Annotated[
    str,
    Field(
        description=(
            "A short name of at most 60 characters that tells the point of the item at a glance."
        )
    ),
]


# What a model writes when it fills a field without answering it.
_FILLERS = frozenset({"", "placeholder", "tbd", "todo", "n/a", "string"})


def _not_a_filler(text: str) -> str:
    if text.strip().strip(".").casefold() in _FILLERS:
        msg = "this only fills the place of an answer: say it in words"
        raise ValueError(msg)
    return text


# A text that has to say something. A filler breaks the schema, so the model is asked again.
Rationale = Annotated[str, AfterValidator(_not_a_filler)]


class OutputModel(BaseModel):  # noqa: D101 - older than the rule
    model_config = ConfigDict(extra="forbid")


class ItemDraft(OutputModel):
    """A draft of an item: a ref of its own, which the other drafts of the step link to, and the
    keys of the items of the document that it takes the place of."""

    ref: str
    supersedes: list[str] = Field(default_factory=list)


def keys_of(list_name: str) -> str:
    """The keys of a value list of the definition, as a phrase for a field description."""
    keys = [
        str(value["key"])
        for value in workflow_definition.latest_definition()
        .documents.value_lists()
        .get(list_name, [])
    ]
    return ", ".join(f"`{key}`" for key in keys)


def value_lines(list_name: str) -> str:
    """The values of a value list of the definition, one line each: its key, title and
    description."""
    return "\n".join(
        f"- `{value['key']}` ({value['title']}): {value['description']}"
        for value in workflow_definition.latest_definition()
        .documents.value_lists()
        .get(list_name, [])
    )


# The report of a node: what the user reads in the chat about what the node did.
Report = Annotated[
    str,
    Field(
        min_length=1,
        description=(
            "One to three sentences to the user, in the output language, about what you did: "
            "what was done in plain words first, then only what needs their attention. "
            "Name things by what they say, never by their key. You may use Markdown for "
            "**bold**, *italic* and a short list; never headings, tables, links or code. "
            "When you name three or more things side by side, write one sentence that "
            "introduces them and then a Markdown list with one `- ` bullet per thing, each on "
            "its own line, instead of a long sentence with commas."
        ),
    ),
]


# The summary of a document: what its content says, for the top of the artifact. It is not the
# report, which says what the step did.
Summary = Annotated[
    str | None,
    Field(
        default=None,
        description=(
            "One or two sentences, in the output language, about what the document says, for the "
            "top of it: the content, not what you did. Null when there is nothing to sum up."
        ),
    ),
]


def _shortened(value: object) -> object:
    """A note that is too long, shortened at a word; anything else is left for the schema."""
    return fit_note(value) if isinstance(value, str) else value


class StepNoteOutput(BaseModel):
    """One short note of a node to the user, written while it worked."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal[LoopNoteKind.DOING, LoopNoteKind.FINDING]
    text: Annotated[str, BeforeValidator(_shortened)] = Field(
        description="The note in plain words: one short sentence, about 100 characters.",
    )


# The notes of a node: how its work went, in a few short lines. The first ones are
# kept, each shortened at a word, so a long answer is shortened instead of refused.
Notes = Annotated[
    list[StepNoteOutput],
    Field(
        min_length=1,
        description=(
            "One to five short notes to the user, in the order you write them, each with a "
            "`kind` and a `text`. Begin with a `doing` note, in the present tense, that says "
            'what you are doing now or are about to do, such as "I am comparing what the '
            'students and the librarians say about booking." Add a `finding` for something '
            "the user may care about, such as a conflict, a gap, a surprise or a problem that "
            "you met on the way; a `finding` says one thing, so two findings are two notes. "
            "Keep every note to one short sentence "
            "of at most 100 characters that names two or three concrete things at most; never "
            'list everything you looked at, and do not join two points with "but" or '
            '"and". A good `finding`: "The idea does not say how a group of eight is '
            'recognised." When there is more to say, write another note instead of a '
            "longer one: the notes arrive one after another, so several short ones read "
            "better than one long one. Write in the output "
            "language, in plain words, as you would explain it to a colleague who does not "
            "build software. Name things by what they say, never by their keys, ids or field "
            "names, and never mention JSON, prompts or tools. Do not repeat the report: notes "
            "tell what you are doing and what you notice on the way, the report tells what the "
            "work ended with. You may use Markdown for **bold** and *italic* only. Always "
            "write the `doing` note; add a `finding` only when you have one, and never pad."
        ),
    ),
]


class AgentNoteOutput(BaseModel):
    """One note of the agent to the later steps of the run, which the user does not read."""

    model_config = ConfigDict(extra="forbid")

    kind: AgentNoteKind = Field(
        description=(
            "`reason`: why you chose what you chose. `left_undone`: what you left undone and why. "
            "`check_next`: what the next step should check."
        )
    )
    text: str = Field(description="One or two sentences that name the items by their keys.")


# What the agent leaves for the later steps: the reasons of its main choices, what it left undone
# and what to check next. They are notes, never facts: a later step checks them against the
# documents.
AgentNotes = Annotated[
    list[AgentNoteOutput],
    Field(
        default_factory=list,
        description=(
            "Notes for the steps that work on these documents after you, never shown to the user: "
            "the reason of a choice that is not obvious from the documents, what you left undone "
            "and why, and what the next step should check. Write the few that matter most; "
            "leave the list empty when there is nothing to add to what the documents say."
        ),
    ),
]


def _findings_only(notes: list[StepNoteOutput]) -> list[StepNoteOutput]:
    """The findings among the notes: what the agent did, the user read while it worked."""
    return [note for note in notes if note.kind is LoopNoteKind.FINDING]


# The notes of a hand-in at the end of a loop: only findings, since the user read what the agent
# did while it worked.
Findings = Annotated[
    list[StepNoteOutput],
    AfterValidator(_findings_only),
    Field(
        default_factory=list,
        max_length=5,
        description=(
            "The findings that you still want the user to read at the end, at most five, each "
            'with `kind` "finding" and a `text`: something the user may care about, such as a '
            "conflict, a gap, a surprise or a problem that you met on the way. A finding says "
            "one thing in one short sentence of at most 100 characters, in the output "
            "language and in plain words. Name things by what they say, never by their keys, "
            "ids or field names. Do not repeat the report, and leave the list empty when you "
            "have no finding."
        ),
    ),
]


class NarratedOutput(OutputModel):
    """An output that tells the user how the work went. `notes` is its first field, so that a
    model that writes the fields in order writes them before the rest, and the server can send
    each note while the answer is still being written."""

    notes: Notes

    def first_notes(self, limit: int) -> list[dict[str, str]]:
        """The first `limit` notes, in the order written."""
        return [{"kind": note.kind, "text": note.text} for note in self.notes[:limit]]


class HandedInOutput(NarratedOutput):
    """What an agent hands in at the end of its loop. Its notes are only findings, since the user
    read what it did while it worked."""

    notes: Findings
