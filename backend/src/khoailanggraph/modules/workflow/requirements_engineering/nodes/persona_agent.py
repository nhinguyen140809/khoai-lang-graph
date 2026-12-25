"""The persona agent: answers the question of the interviewer as the persona of the interview."""

import json
from typing import Any

from khoailanggraph.modules.workflow.application.run_context import RunContext
from khoailanggraph.modules.workflow.requirements_engineering import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_engineering import (
    kinds,
    node_ids,
    orchestrator,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.interviews import (
    INTERVIEWER_KEY,
    merge_transcripts,
    recent_messages,
    transcript_of,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.model_calls import (
    invoke,
    language_name,
)
from khoailanggraph.modules.workflow.requirements_engineering.outputs import (
    PersonaAnswerOutput,
)
from khoailanggraph.modules.workflow.requirements_engineering.persona_knowledge import (
    persona_knowledge,
)
from khoailanggraph.modules.workflow.requirements_engineering.state import (
    REState,
)
from khoailanggraph.modules.workflow.requirements_engineering.step import (
    StepContext,
    safe_node,
)
from khoailanggraph.modules.workflow.requirements_engineering.views import (
    prompt_view,
    transcript_lines,
)
from khoailanggraph.shared.agents.closed_fields import SCHEMA_SAYS_ALL
from khoailanggraph.shared.text import shorten_to_sentence


@safe_node(node_ids.PERSONA_AGENT)
def persona_agent_node(  # noqa: D103 - older than the rule
    state: REState,
    context: RunContext,
    step: StepContext,
) -> dict[str, Any]:
    run_config = step.run_config
    entries = step.entries
    persona = orchestrator.active_persona(state, entries)
    transcript, messages = transcript_of(step, persona)
    turn_no = int(state["interview_turn"]) + 1

    question = next(
        (
            str(entry["content"]["content"])
            for entry in reversed(messages)
            if entry["content"]["speaker"] == INTERVIEWER_KEY
        ),
        None,
    )
    if question is None:
        msg = f"no interviewer question to answer for persona {persona['key']}"
        raise ValueError(msg)

    recent = recent_messages(context, messages)
    answer: PersonaAnswerOutput = invoke(
        roles.PERSONA_AGENT,
        context,
        PersonaAnswerOutput,
        {
            "output_language": language_name(run_config),
            "persona": json.dumps(prompt_view(persona), ensure_ascii=False),
            "knowledge": persona_knowledge(step.entries, step.project_id, persona, context.limits),
            "question": question,
            "conversation": "\n".join(transcript_lines(persona["key"], recent)) or "(none)",
        },
        SCHEMA_SAYS_ALL,
    )

    step.changes.add_item(
        transcript["artifact_id"],
        kinds.INTERVIEW_MESSAGE,
        {
            "turn": turn_no,
            "speaker": str(persona["key"]),
            "content": shorten_to_sentence(answer.answer, context.limits.persona_max_answer_chars),
            "iteration": int(state["iteration_count"]),
            "topic": messages[-1]["content"].get("topic"),
            "message_kind": "answer",
            "follows_up_on": None,
            "covers": [],
        },
    )
    closed = step.changes.update_artifact_content(
        transcript["artifact_id"],
        dict(transcript["content"]) | {"turn_count": turn_no},
    )
    return {
        "interview_transcripts": merge_transcripts(state, dict(closed)),
        "interview_turn": turn_no,
    }
