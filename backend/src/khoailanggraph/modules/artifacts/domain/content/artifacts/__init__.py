"""Content models of the artifact kinds of workflow definition version 2."""

from khoailanggraph.modules.artifacts.domain.content.artifacts.elicitation_plan import (
    ElicitationPlanContent,
)
from khoailanggraph.modules.artifacts.domain.content.artifacts.interview_transcript import (
    InterviewTranscriptContent,
)
from khoailanggraph.modules.artifacts.domain.content.artifacts.persona_catalog import (
    PersonaCatalogContent,
    StakeholderGroupContent,
)
from khoailanggraph.modules.artifacts.domain.content.artifacts.product_backlog import (
    ProductBacklogContent,
)
from khoailanggraph.modules.artifacts.domain.content.artifacts.requirement_specification import (
    Definition,
    RequirementSpecificationContent,
)
from khoailanggraph.modules.artifacts.domain.content.artifacts.requirements_analysis import (
    RequirementsAnalysisContent,
)
from khoailanggraph.modules.artifacts.domain.content.artifacts.research_corpus import (
    ResearchCorpusContent,
)
from khoailanggraph.modules.artifacts.domain.content.artifacts.validation_report import (
    ValidationReportContent,
)

__all__ = [
    "Definition",
    "ElicitationPlanContent",
    "InterviewTranscriptContent",
    "PersonaCatalogContent",
    "ProductBacklogContent",
    "RequirementSpecificationContent",
    "RequirementsAnalysisContent",
    "ResearchCorpusContent",
    "StakeholderGroupContent",
    "ValidationReportContent",
]
