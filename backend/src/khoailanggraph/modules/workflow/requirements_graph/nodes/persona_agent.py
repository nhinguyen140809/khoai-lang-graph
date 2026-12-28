"""The persona agent: answers the question of the interviewer as the persona of the interview."""

import json

from khoailanggraph.modules.artifacts.domain.content.items import InterviewMessageContent
from khoailanggraph.modules.workflow.application.run_context import RunContext
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    prompt_view,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    kinds,
    node_ids,
    value_lists,
)
from khoailanggraph.modules.workflow.requirements_graph.elicitation.interviews import (
    INTERVIEWER_KEY,
    merge_transcripts,
    remembered_interview,
    transcript_of,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    invoke,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.interview_outputs import (
    PersonaAnswerOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.personas import orchestrator
from khoailanggraph.modules.workflow.requirements_graph.personas.persona_knowledge import (
    persona_knowledge,
)
from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
    AgentSettings,
)
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    REState,
    REStateUpdate,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
    StepContext,
    safe_node,
)
from khoailanggraph.shared.agents.closed_fields import SCHEMA_SAYS_ALL
from khoailanggraph.shared.agents.context import EMPTY_INPUT
from khoailanggraph.shared.texts.plain_text import shorten_to_sentence


@safe_node(node_ids.PERSONA_AGENT)
def persona_agent_node(  # noqa: D103 - older than the rule
    state: REState,
    context: RunContext,
    step: StepContext,
) -> REStateUpdate:
    run_config = step.run_config
    entries = step.entries
    persona = orchestrator.active_persona(state, entries)
    transcript, messages = transcript_of(step, persona)
    turn_no = int(state["interview_turn"]) + 1

    question = next(
        (
            message.content
            for message in (
                content_of(entry, InterviewMessageContent) for entry in reversed(messages)
            )
            if message.speaker == INTERVIEWER_KEY
        ),
        None,
    )
    if question is None:
        msg = f"no interviewer question to answer for persona {persona['key']}"
        raise ValueError(msg)

    # The persona reads the summary that the interviewer made, and never makes one: it reads
    # nothing but its own interview.
    memory = remembered_interview(
        context,
        step,
        roles.PERSONA_AGENT,
        transcript=transcript,
        persona=persona,
        messages=messages,
        makes_summary=False,
    )
    answer: PersonaAnswerOutput = invoke(
        roles.PERSONA_AGENT,
        context,
        PersonaAnswerOutput,
        {
            "output_language": run_config.output_language.english_name,
            "persona": json.dumps(prompt_view(persona), ensure_ascii=False),
            "knowledge": persona_knowledge(
                step.entries, step.project_id, persona, context.element(AgentSettings)
            ),
            "question": question,
            "interview_summary": memory.summary,
            "conversation": "\n".join(item.text for item in memory.word_for_word) or EMPTY_INPUT,
        },
        SCHEMA_SAYS_ALL,
    )

    step.changes.add_item(
        transcript["artifact_id"],
        kinds.INTERVIEW_MESSAGE,
        {
            "turn": turn_no,
            "speaker": str(persona["key"]),
            "content": shorten_to_sentence(
                answer.answer, context.element(AgentSettings).persona_max_answer_chars
            ),
            "iteration": int(state["iteration_count"]),
            "topic": content_of(messages[-1], InterviewMessageContent).topic,
            "message_kind": value_lists.ANSWER_MESSAGE,
            "follows_up_on": None,
            "covers": [],
        },
    )
    closed = step.changes.update_artifact_content(
        transcript["artifact_id"],
        dict(transcript["content"]) | {"turn_count": turn_no},
    )
    return {
        "interview_transcripts": merge_transcripts(state, closed),
        "interview_turn": turn_no,
    }
