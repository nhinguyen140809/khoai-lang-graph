"""What the model of a role that works with tools reads from its loop itself."""

from __future__ import annotations

import json

from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.shared.agents.loop import HandInWords, LoopWords
from khoailanggraph.shared.agents.middleware.loop_context import LoopContextWords
from khoailanggraph.shared.agents.validation_issues import describe_issues
from khoailanggraph.shared.files.prompt_files import fill, load_text

REFUSED_CALL = load_text(GRAPH_PACKAGE, "_refused_call", 1)
UNKNOWN_TOOL = load_text(GRAPH_PACKAGE, "_unknown_tool", 1)
RESULT_CUT = load_text(GRAPH_PACKAGE, "_tool_result_cut", 1)
RESULT_CLEARED = load_text(GRAPH_PACKAGE, "_tool_result_cleared", 1)

STEP_LOOP_WORDS = LoopWords(
    refused=lambda issues: fill(REFUSED_CALL, {"issues": describe_issues(issues)}),
    unknown_tool=lambda names: fill(UNKNOWN_TOOL, {"tools": ", ".join(names)}),
    no_calls_left=load_text(GRAPH_PACKAGE, "_no_tool_calls_left", 1),
    last_turn=load_text(GRAPH_PACKAGE, "_last_turn", 1),
    hand_in=HandInWords(
        after_errors=load_text(GRAPH_PACKAGE, "_hand_in_after_errors", 1),
        again=load_text(GRAPH_PACKAGE, "_hand_in_again", 1),
    ),
    ask_alone=load_text(GRAPH_PACKAGE, "_ask_alone", 1),
)

STEP_CONTEXT_WORDS = LoopContextWords(
    result_cut=lambda shown, total: fill(RESULT_CUT, {"shown": str(shown), "total": str(total)}),
    result_cleared=lambda tool, arguments: fill(
        RESULT_CLEARED, {"tool": tool, "arguments": json.dumps(arguments, ensure_ascii=False)}
    ),
)
