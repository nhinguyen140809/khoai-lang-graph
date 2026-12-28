"""How the fake chat model plays the loop of the corpus builder: the searches of the demo dataset
first, then the pages of the demo corpus kept by the ids that the results gave them, then the
hand-in."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

from langchain_core.messages import AIMessage, BaseMessage, ToolCall, ToolMessage

from khoailanggraph.modules.workflow.requirements_graph.nodes.source_selection import (
    SOURCES_SELECT,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    CorpusBuilderOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.research.corpus_search import SEARCH_TOOL
from support.demo_answers import invoke_demo
from support.fake_loop_turns import corrected_calls, usage

if TYPE_CHECKING:
    from collections.abc import Sequence

    from pydantic import BaseModel

_SUBMIT_TOOL = "step_submit"
# A page of the results of a search: its id, its title, its publisher and its address.
_RESULT_LINE = re.compile(r"^\[(H\d+)\] (.*?) \| (.*?) \| (\S+)", re.MULTILINE)
# The tag of the prompt that lists the uploads, one JSON object per line.
_UPLOADS = re.compile(r"<uploads>\n(.*?)\n</uploads>", re.DOTALL)
# The address under which the demo corpus names an upload, which the prompt lists without one.
_UPLOAD_URL = "upload://{hit_id}"


def plays_corpus_loop(tools: Sequence[type[BaseModel]]) -> bool:
    """Whether the tools of a loop are those of the corpus builder."""
    return any(tool.__name__ == SEARCH_TOOL for tool in tools)


def corpus_turn(
    demo: Any, tools: Sequence[type[BaseModel]], messages: Sequence[BaseMessage]
) -> AIMessage:
    """The next turn of the loop of the corpus builder."""
    system = str(messages[0].content) if messages[0].type == "system" else ""
    task = str([message for message in messages if message.type == "human"][-1].content)
    turns = [message for message in messages if isinstance(message, AIMessage)]
    called = [call["name"] for turn in turns for call in turn.tool_calls]
    corrected = corrected_calls(demo, messages)
    if corrected:
        return AIMessage(
            content="", tool_calls=corrected, usage_metadata=usage(messages, corrected)
        )
    if _SUBMIT_TOOL in called:
        return AIMessage(content="I have handed in my work.")
    number = f"{len(turns)}_0"
    if all(name == SEARCH_TOOL for name in called):
        searched = invoke_demo(demo, SEARCH_TOOL, system, task)
        if searched is not None:
            return _calls(messages, _call(SEARCH_TOOL, searched, number))
    answer, hit_ids = _demo_corpus(demo, system, task, messages)
    if SOURCES_SELECT not in called:
        items = [
            {
                "ref": source.ref,
                "hit_id": hit_ids[source.url],
                "source_type": source.source_type,
                "relevance_reason": source.relevance_reason,
            }
            for source in answer.sources
            if source.url in hit_ids
        ]
        if items:
            return _calls(messages, _call(SOURCES_SELECT, {"items": items}, number))
    submit = next(tool for tool in tools if tool.__name__ == _SUBMIT_TOOL)
    handed_in = answer.model_dump(mode="json", include=set(submit.model_fields))
    return _calls(messages, _call(_SUBMIT_TOOL, handed_in, number))


def _demo_corpus(
    demo: Any, system: str, task: str, messages: Sequence[BaseMessage]
) -> tuple[CorpusBuilderOutput, dict[str, str]]:
    """The demo corpus of the pages that the searches found and of the uploads, as the one-call
    corpus builder reads them, with the id of each page by its address."""
    hits: list[dict[str, str]] = []
    hit_ids: dict[str, str] = {}
    for message in messages:
        if not isinstance(message, ToolMessage):
            continue
        for hit_id, title, publisher, url in _RESULT_LINE.findall(str(message.content)):
            hits.append({"title": title, "publisher": publisher, "url": url})
            hit_ids[url] = hit_id
    uploads = _UPLOADS.search(task)
    for line in (uploads.group(1) if uploads else "").splitlines():
        if line.startswith("{"):
            upload = dict(json.loads(line))
            url = _UPLOAD_URL.format(hit_id=upload["hit_id"])
            hits.append({**upload, "url": url})
            hit_ids[url] = str(upload["hit_id"])
    listed = "\n".join(json.dumps(hit, ensure_ascii=False) for hit in hits)
    answer = invoke_demo(demo, CorpusBuilderOutput.__name__, system, listed) or {}
    return CorpusBuilderOutput.model_validate(answer), hit_ids


def _call(name: str, args: dict[str, Any], number: str) -> ToolCall:
    return {"name": name, "args": args, "id": f"call_{number}", "type": "tool_call"}


def _calls(messages: Sequence[BaseMessage], call: ToolCall) -> AIMessage:
    return AIMessage(content="", tool_calls=[call], usage_metadata=usage(messages, [call]))
