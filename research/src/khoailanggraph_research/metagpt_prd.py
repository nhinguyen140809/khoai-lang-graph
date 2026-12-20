"""MetaGPT-WritePRD: one call that fills the fields of the PRD of MetaGPT's product manager.

The keys, types and instructions are those of the nodes that MetaGPT uses for a new PRD
(`metagpt/actions/write_prd_an.py`, MetaGPT, MIT license). Their examples, which are about a
game, are left out
except that of the requirement pool, which fixes its shape, and the other agents and procedures of MetaGPT are not run. The requirements
of the package are the requirement pool, which MetaGPT limits to five.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

PRIORITIES = {"P0": "must", "P1": "should", "P2": "could"}
# The model is held to the schema but does not read its descriptions, so the instructions of the
# nodes go into the prompt, as MetaGPT puts them there.
INSTRUCTIONS = {
    "language": (
        "Provide the language used in the project, typically matching the user's requirement "
        "language."
    ),
    "programming_language": (
        "Mainstream programming language. If not specified in the requirements, use Vite, "
        "React, MUI, Tailwind CSS."
    ),
    "original_requirements": ("Place the original user's requirements here."),
    "project_name": (
        'According to the content of "Original Requirements," name the project using snake '
        "case style, like 'game_2048' or 'simple_crm'."
    ),
    "product_goals": ("Provide up to three clear, orthogonal product goals."),
    "user_stories": ("Provide up to 3 to 5 scenario-based user stories."),
    "competitive_analysis": ("Provide 5 to 7 competitive products."),
    "competitive_quadrant_chart": (
        "Use mermaid quadrantChart syntax. Distribute scores evenly between 0 and 1"
    ),
    "requirement_analysis": ("Provide a detailed analysis of the requirements."),
    "requirement_pool": (
        "List down the top-5 requirements with their priority (P0, P1, P2). Each entry is two "
        'strings, as in [["P0", "The main code ..."], ["P0", "The game algorithm ..."]].'
    ),
    "ui_design_draft": (
        "Provide a simple description of UI elements, functions, style, and layout."
    ),
    "anything_unclear": (
        "Mention any aspects of the project that are unclear and try to clarify them."
    ),
}
SYSTEM = (
    "You are a product manager. Fill every field of the product requirement document (PRD) "
    "for the requirements of the user.\n\n"
    + "\n".join(f"- {key}: {instruction}" for key, instruction in INSTRUCTIONS.items())
)


class Prd(BaseModel):
    language: str
    programming_language: str
    original_requirements: str
    project_name: str
    product_goals: list[str]
    user_stories: list[str]
    competitive_analysis: list[str]
    competitive_quadrant_chart: str
    requirement_analysis: str
    requirement_pool: list[list[str]]
    ui_design_draft: str
    anything_unclear: str


def context(brief: str) -> str:
    """The context that MetaGPT gives the call for a new PRD."""
    return f"### Project Name\n\n### Original Requirements\n{brief}\n\n### Search Information\n-"


def requirements_of(prd: Prd) -> list[dict[str, Any]]:
    """The requirement pool in the form of a package. MetaGPT gives no title and no type."""
    found = []
    for entry in prd.requirement_pool:
        priority = next((PRIORITIES[part] for part in entry if part in PRIORITIES), "")
        statement = " ".join(part for part in entry if part not in PRIORITIES).strip()
        if statement:
            found.append(
                {
                    "title": "",
                    "statement": statement,
                    "type": "",
                    "priority": priority,
                    "acceptance_criteria": [],
                }
            )
    if not found:
        msg = "the requirement pool is empty"
        raise ValueError(msg)
    return found
