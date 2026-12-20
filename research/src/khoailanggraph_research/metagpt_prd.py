"""MetaGPT-WritePRD: one call that fills the fields of the PRD of MetaGPT's product manager.

The keys, types and instructions are those of the nodes that MetaGPT uses for a new PRD
(`metagpt/actions/write_prd_an.py`, MetaGPT, MIT license). Their examples, which are about a
game, are left out, and the other agents and procedures of MetaGPT are not run. The requirements
of the package are the requirement pool, which MetaGPT limits to five.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

PRIORITIES = {"P0": "must", "P1": "should", "P2": "could"}
SYSTEM = (
    "You are a product manager. Fill every field of the product requirement document (PRD) "
    "for the requirements of the user."
)


def _node(instruction: str) -> Any:
    return Field(description=instruction)


class Prd(BaseModel):
    language: str = _node(
        "Provide the language used in the project, typically matching the user's requirement "
        "language."
    )
    programming_language: str = _node(
        "Mainstream programming language. If not specified in the requirements, use Vite, React, "
        "MUI, Tailwind CSS."
    )
    original_requirements: str = _node("Place the original user's requirements here.")
    project_name: str = _node(
        'According to the content of "Original Requirements," name the project using snake case '
        "style, like 'game_2048' or 'simple_crm'."
    )
    product_goals: list[str] = _node("Provide up to three clear, orthogonal product goals.")
    user_stories: list[str] = _node("Provide up to 3 to 5 scenario-based user stories.")
    competitive_analysis: list[str] = _node("Provide 5 to 7 competitive products.")
    competitive_quadrant_chart: str = _node(
        "Use mermaid quadrantChart syntax. Distribute scores evenly between 0 and 1"
    )
    requirement_analysis: str = _node("Provide a detailed analysis of the requirements.")
    requirement_pool: list[list[str]] = _node(
        "List down the top-5 requirements with their priority (P0, P1, P2)."
    )
    ui_design_draft: str = _node(
        "Provide a simple description of UI elements, functions, style, and layout."
    )
    anything_unclear: str = _node(
        "Mention any aspects of the project that are unclear and try to clarify them."
    )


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
