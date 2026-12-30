"""The layout of a kind, derived from its content schema."""

from __future__ import annotations

from khoailanggraph.modules.artifacts.domain.content.registry import schema_dict
from khoailanggraph.modules.artifacts.domain.kinds.kind_layouts import layout_of
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind


def test_the_fields_keep_the_order_and_the_titles_of_the_schema() -> None:
    kind = ItemKind("spec_requirement")
    schema = schema_dict(kind)

    layout = layout_of(kind)

    assert [field.name for field in layout.fields] == schema["x-ui-field-order"]
    assert all(
        field.title == schema["properties"][field.name].get("title", field.name)
        for field in layout.fields
    )


def test_a_conversation_names_its_participants_and_its_messages_their_speaker() -> None:
    transcript = layout_of(ArtifactKind("interview_transcript"))
    message = layout_of(ItemKind("interview_message"))

    assert transcript.is_transcript
    assert transcript.participants_field == "participants"
    assert message.role_field == "speaker"
    assert message.title_field == "content"


def test_a_kind_with_no_role_has_none() -> None:
    layout = layout_of(ArtifactKind("requirement_specification"))

    assert not layout.is_transcript
    assert layout.role_field is None
    assert layout.participants_field is None


def test_the_text_fields_hold_written_words_and_no_fixed_values() -> None:
    requirement = layout_of(ItemKind("spec_requirement"))
    message = layout_of(ItemKind("interview_message"))

    assert requirement.text_fields == (
        "title",
        "statement",
        "rationale",
        "acceptance_criteria",
        "fit_criterion",
    )
    assert "topic" not in message.text_fields, "its values come from the plan"
    assert "message_kind" not in message.text_fields, "its values come from a value list"


def test_the_whole_text_of_a_source_is_left_out_of_the_search() -> None:
    source = layout_of(ItemKind("source_document"))

    assert "text" not in source.text_fields
    assert {"title", "excerpt", "relevance_reason"} <= set(source.text_fields)
