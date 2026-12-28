"""What the model of the assistant reads from its loop itself: the words that name its own tool
that hands in, and those that every loop of the app shares."""

from __future__ import annotations

from khoailanggraph.modules.workflow.assistance.definition import GRAPH_PACKAGE
from khoailanggraph.modules.workflow.requirements_graph.tools.loop_words import (
    STEP_LOOP_WORDS,
)
from khoailanggraph.shared.agents.loop import LoopWords
from khoailanggraph.shared.files.prompt_files import load_text, load_tool_description

# The tool with which the assistant hands in its decision.
ANSWER_SUBMIT = "answer_submit"
ANSWER_SUBMIT_DESCRIPTION = load_tool_description(GRAPH_PACKAGE, ANSWER_SUBMIT)
ANSWER_HANDED_IN = load_text(GRAPH_PACKAGE, "_answer_handed_in", 1)

ASSISTANT_LOOP_WORDS = LoopWords(
    refused=STEP_LOOP_WORDS.refused,
    unknown_tool=STEP_LOOP_WORDS.unknown_tool,
    no_calls_left=load_text(GRAPH_PACKAGE, "_no_reads_left", 1),
    last_turn=load_text(GRAPH_PACKAGE, "_last_answer_turn", 1),
    hand_in=STEP_LOOP_WORDS.hand_in,
)
