"""The trace of a run reads as text: each step, what it used, what it noted and what it asked."""

from __future__ import annotations

from builders import record
from khoailanggraph_evals.trace_page import as_trace

USAGE = {
    "input_tokens": 3000,
    "output_tokens": 200,
    "cache_read_tokens": 0,
    "cost_usd": 0.0012,
    "duration_ms": 1500,
}


def step(sequence: int, node: str, **changes):
    return {
        "sequence": sequence,
        "node": node,
        "status": "succeeded",
        "model_id": "model-a",
        "llm_calls": 1,
        "usage": USAGE,
        "notes": [],
        "error": None,
        **changes,
    }


def traced():
    searched = {"kind": "tool", "tool": "search", "text": "Looking for\nbakers."}
    run = {
        "id": "run1",
        "number": 1,
        "status": "failed",
        "current_stage": "backlog",
        "iteration_count": 0,
        "step_count": 2,
        "error": {"code": "node_failed", "message": "validator_node: wrong category."},
        "usage": USAGE,
    }
    checkpoint = {
        "node": "checkpoint_plan",
        "purpose": "ask",
        "status": "resolved",
        "prompt": "A few questions.",
        "questions": [{"key": "scope", "prompt": "One shop?", "choices": [{"label": "Yes"}]}],
        "options": [],
        "decision": {"option": None, "feedback": None, "answers": {"scope": "Yes"}},
    }
    steps = [
        step(1, "corpus_builder", notes=[searched]),
        step(2, "validator", status="failed", error="wrong category"),
    ]
    return {"runs": [run], "steps": {"run1": steps}, "interrupts": {"run1": [checkpoint]}}


def test_each_step_is_a_row_with_what_it_used():
    text = as_trace(traced(), record())
    assert (
        "| 1 | corpus_builder | succeeded | model-a | 1 | 3000 | 200 | 0 | 0.0012 | 1.5 |" in text
    )


def test_a_failed_run_says_where_and_why():
    text = as_trace(traced(), record())
    assert "Status: failed, at stage backlog, after 0 reworks and 2 steps." in text
    assert "Error: node_failed: validator_node: wrong category." in text
    assert "#### 2. validator (failed)\n\n- Error: wrong category" in text


def test_the_notes_and_the_questions_of_the_agents_are_kept():
    text = as_trace(traced(), record())
    assert "- Tool search: Looking for bakers." in text
    assert "- Question `scope`: One shop? Choices: Yes." in text
    assert "- Decision:\n  - Answers:\n    - Scope: Yes" in text
