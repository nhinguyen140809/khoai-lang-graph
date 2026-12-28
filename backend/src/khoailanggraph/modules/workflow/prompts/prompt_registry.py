"""Prompt loading and assembly (docs/architecture/prompts.md).

Every agent role and version has one Markdown file with YAML front matter,
kept beside the graph and versioned like code. The system part is fixed for
every call of a role within a run (provider prompt-cache friendly); the user
part carries the changing data. This module loads, validates and assembles
those files — no prompt text lives in Python. The common settings, which the roles of every workflow
may name, are kept in one place beside the workflows.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import TYPE_CHECKING

from pydantic import BaseModel, TypeAdapter
from yaml import safe_load

from khoailanggraph.shared.agents.chat_messages import SystemMessage, UserMessage
from khoailanggraph.shared.files.prompt_files import (
    PLACEHOLDER,
    fill,
    load_text,
    read_prompt_file,
    strip_comments,
)
from khoailanggraph.shared.kernel.agent_role import AgentRole

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.shared.agents.chat_messages import ChatMessage


_REQUIRED_SYSTEM_H2 = ["role", "goal", "inputs", "procedure", "rules"]
_OPTIONAL_SYSTEM_H2 = ["skills", "output", "examples"]
# The sections of the System part in the order they may appear.
_SYSTEM_H2_ORDER = ["role", "goal", "skills", "inputs", "procedure", "rules", "output", "examples"]
_REQUIRED_USER_H2 = ["context", "task"]


class PromptInput(BaseModel):
    """One declared input, rendered as one `{{ name }}` placeholder."""

    name: str
    part: str
    description: str = ""


_PROMPT_INPUTS = TypeAdapter(list[PromptInput])


class LoadedPrompt(BaseModel):
    """The validated face of one `<role>.v<version>.md` file.

    `system` is the whole System part: the common settings of the app first when the prompt
    names a version of them (`common` in its front matter), then the sections of the role."""

    role: AgentRole
    version: int
    description: str
    output: str
    inputs: list[PromptInput]
    system: str
    user: str


# The package whose `prompts` folder holds the common settings that every workflow names.
COMMON_PACKAGE = "khoailanggraph.modules.workflow"
COMMON_HEADING = "# Your role in this step"
# The topic that opens the common settings: it names them and says what the app is, so a prompt
# that takes any topic takes this one first.
FIRST_COMMON_TOPIC = "app"
_COMMON_TOPIC_PATTERN = re.compile(r"^([a-z][a-z_]*)\.v([1-9][0-9]*)$")


def _common_of(role: AgentRole, version: int, declared: object) -> str:
    """The common settings that a prompt names in `common`, in the order it names them.

    `common` is either one version of the whole common settings (`common: 1`, the form of the first
    prompts) or a list of topics, each with its version (`common: [app.v1, writing.v1]`), so that
    a role reads only the topics that concern it."""
    if declared is None or declared == 0:
        return ""
    if isinstance(declared, int):
        return load_text(COMMON_PACKAGE, "_common", declared)
    if not isinstance(declared, list) or not declared:
        msg = f"prompt for '{role}' v{version}: common must be a version or a list of topics"
        raise ValueError(msg)
    matches = [_COMMON_TOPIC_PATTERN.match(str(entry)) for entry in declared]
    if any(match is None for match in matches):
        msg = f"prompt for '{role}' v{version}: each common topic is written as <topic>.v<n>"
        raise ValueError(msg)
    topics = [(m.group(1), int(m.group(2))) for m in matches if m is not None]
    names = [topic for topic, _ in topics]
    if names[0] != FIRST_COMMON_TOPIC or len(set(names)) != len(names):
        msg = (
            f"prompt for '{role}' v{version}: common starts with '{FIRST_COMMON_TOPIC}' "
            "and names each topic once"
        )
        raise ValueError(msg)
    return "\n\n".join(load_text(COMMON_PACKAGE, f"_{topic}", number) for topic, number in topics)


def load_prompt(graph_package: str, role: AgentRole, version: int) -> LoadedPrompt:
    """Ingest and validate one prompt file of one graph."""
    raw = strip_comments(read_prompt_file(graph_package, role, version))
    if not raw.startswith("---\n") or "\n---\n" not in raw[4:]:  # noqa: PLR2004 - older than the rule
        msg = f"prompt for '{role}' v{version} must start with a YAML front-matter block"
        raise ValueError(msg)

    front_matter_text, _, markdown = raw[4:].partition("\n---\n")
    meta_raw = safe_load(front_matter_text)
    if not isinstance(meta_raw, dict):
        msg = f"prompt for '{role}' v{version} must hold a mapping in its front matter"
        raise ValueError(msg)  # noqa: TRY004 - older than the rule
    front: dict[str, object] = dict(meta_raw)

    declared_role = str(front.get("role", ""))
    declared_version = int(str(front.get("version", "0")))
    if declared_role != role or declared_version != version:
        msg = (
            f"prompt for '{role}' v{version} declares '{declared_role}' "
            f"v{declared_version}; file name and front matter must match"
        )
        raise ValueError(msg)

    inputs = _PROMPT_INPUTS.validate_python(front.get("inputs", []))
    if "output" not in front:  # noqa: PLR2004 - older than the rule
        msg = f"prompt for '{role}' v{version} must name its output model"
        raise ValueError(msg)

    parsed = _split_sections(markdown)
    _validate_system_sections(role, version, parsed["system"])
    _validate_user_sections(role, version, parsed["user"])
    common = _common_of(role, version, front.get("common"))
    if common:
        parsed["system"] = f"{common}\n\n{COMMON_HEADING}\n\n{parsed['system'].strip()}\n"
    _validate_placeholders(role, version, parsed, inputs)

    return LoadedPrompt(
        role=role,
        version=version,
        description=str(front.get("description", "")),
        output=str(front["output"]),
        inputs=inputs,
        system=parsed["system"].strip() + "\n",
        user=parsed["user"].strip() + "\n",
    )


def _split_sections(markdown: str) -> dict[str, str]:
    if "# System" not in markdown or "# User" not in markdown:  # noqa: PLR2004 - older than the rule
        msg = "prompt must contain one # System part and one # User part"
        raise ValueError(msg)
    system, _, user = markdown.partition("# User")
    return {"system": system.replace("# System", "", 1), "user": user}


def _validate_system_sections(role: AgentRole, version: int, system: str) -> None:
    titles = [line[3:].strip().lower() for line in system.splitlines() if line.startswith("## ")]
    allowed = _REQUIRED_SYSTEM_H2 + _OPTIONAL_SYSTEM_H2
    for title in titles:
        if title not in allowed:
            msg = f"prompt '{role}' v{version}: unknown System section '{title}'"
            raise ValueError(msg)
    required_present = [title for title in titles if title in _REQUIRED_SYSTEM_H2]
    in_order = titles == sorted(titles, key=_SYSTEM_H2_ORDER.index)
    if required_present != _REQUIRED_SYSTEM_H2 or not in_order:
        msg = (
            f"prompt '{role}' v{version}: System sections must appear in the order "
            f"{_SYSTEM_H2_ORDER} (the optional ones may be left out); found {titles}"
        )
        raise ValueError(msg)


def _validate_user_sections(role: AgentRole, version: int, user: str) -> None:
    titles = [line[3:].strip().lower() for line in user.splitlines() if line.startswith("## ")]
    if titles != _REQUIRED_USER_H2:
        msg = (
            f"prompt '{role}' v{version}: the User part needs exactly the sections "
            f"{_REQUIRED_USER_H2} in that order, then the XML-tagged data"
        )
        raise ValueError(msg)


def _validate_placeholders(
    role: AgentRole,
    version: int,
    parts: dict[str, str],
    inputs: Sequence[PromptInput],
) -> None:
    declared = {item.name: item for item in inputs}
    for part_name, text in parts.items():
        for name in PLACEHOLDER.findall(text):
            declared_input = declared.get(name)
            if declared_input is None:
                msg = f"prompt '{role}' v{version}: placeholder '{name}' has no declared input"
                raise ValueError(msg)
            if declared_input.part != part_name:
                msg = (
                    f"prompt '{role}' v{version}: input '{name}' is declared for the "
                    f"{declared_input.part} part but used in the {part_name} part"
                )
                raise ValueError(msg)
    for item in inputs:
        if f"{{{{ {item.name} }}}}" not in parts[item.part]:
            msg = f"prompt '{role}' v{version}: input '{item.name}' is declared but never used"
            raise ValueError(msg)


def assemble_prompt(
    prompt: LoadedPrompt,
    values: Mapping[str, str],
    stable_through: str | None = None,
) -> list[ChatMessage]:
    """Build the pair of messages: the system message first, then the user message.

    Every declared placeholder must be present in `values` — a node that
    forgets an input fails loudly instead of sending an empty tag.

    The system message stays the same from call to call. The user message does up to the end of
    the line of the placeholder `stable_through`, the last input that changes rarely; without it,
    no part of the user message is marked as stable.
    """
    for input_spec in prompt.inputs:
        if input_spec.name not in values:
            msg = f"prompt '{prompt.role}': input '{input_spec.name}' was not provided"
            raise ValueError(msg)

    system = fill(prompt.system, values).strip()
    user = fill(prompt.user, values).strip()
    return [
        SystemMessage(system, stable_prefix_chars=len(system)),
        UserMessage(user, stable_prefix_chars=_stable_chars(prompt.user, values, stable_through)),
    ]


def _stable_chars(template: str, values: Mapping[str, str], through: str | None) -> int:
    """How many characters of the filled user text come before the end of the line that holds the
    placeholder `through`; 0 when the user part does not hold it."""
    token = f"{{{{ {through} }}}}"
    if through is None or token not in template:
        return 0
    end = template.find("\n", template.index(token) + len(token))
    head = template if end < 0 else template[:end]
    return len(fill(head, values).lstrip())


@lru_cache
def load_cached(graph_package: str, role: AgentRole, version: int) -> LoadedPrompt:
    """Parse once per process (prompts are versioned and immutable; tests load all)."""
    return load_prompt(graph_package, role, version)
