"""What is shared of a run holds the work of the agents and not the pages of others."""

from __future__ import annotations

from builders import item, project, record
from khoailanggraph_evals.publish import as_markdown, without_pages


def documents():
    page = item("s", "source_document", title="Rooms", url="https://a.example", text="Whole page.")
    said = item("m", "interview_message", speaker="interviewer", content="Who\npays?")
    wanted = item("r", "spec_requirement", title="Limit", acceptance_criteria=["One", "Two"])
    content = project(*({**one, "key": one["id"]} for one in (page, said, wanted)))
    return {**content, "artifacts": [{"id": "a1", "title": "Everything", "content": None}]}


def test_the_text_of_a_page_is_left_out_and_its_address_kept():
    (page, *_) = without_pages(documents())["items"]
    assert page["content"] == {"title": "Rooms", "url": "https://a.example"}


def test_the_page_for_a_reader_holds_the_idea_and_each_item():
    text = as_markdown(without_pages(documents()), record())
    assert "- Idea: Book rooms." in text
    assert "- **Interviewer:** Who pays?" in text
    assert "### Spec requirement: Limit (r, draft)" in text
    assert "- Acceptance criteria:\n  - One\n  - Two" in text
    assert "Whole page" not in text


def test_a_conversation_reads_in_the_order_it_was_said_with_the_names_of_the_speakers():
    asked = item("q", "interview_message", position=1, speaker="interviewer", content="Who pays?")
    told = item("a", "interview_message", position=2, speaker="PER-001", content="The club.")
    later = item("q2", "interview_message", position=10, speaker="interviewer", content="When?")
    content = project(
        *({**one, "key": key} for one, key in ((later, "#10"), (told, "#2"), (asked, "#1")))
    )
    participants = [
        {"key": "interviewer", "name": "Interviewer"},
        {"key": "PER-001", "name": "Ana"},
    ]
    artifact = {"id": "a1", "title": "Interview", "content": {"participants": participants}}
    text = as_markdown({**content, "artifacts": [artifact]}, record())
    said = [line for line in text.splitlines() if line.startswith("- **")]
    assert said == [
        "- **Interviewer:** Who pays?",
        "- **Ana:** The club.",
        "- **Interviewer:** When?",
    ]


def test_an_item_without_a_title_has_a_heading_without_one():
    seen = item("o", "stakeholder_observation", evidence="Counts by hand.")
    content = project({**seen, "key": "OBS-001"})
    page = {**content, "artifacts": [{"id": "a1", "title": "Corpus", "content": None}]}
    assert "### Stakeholder observation (OBS-001, draft)" in as_markdown(page, record())
