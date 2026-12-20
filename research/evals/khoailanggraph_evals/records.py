"""What one run of a case leaves behind, and where."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from khoailanggraph_evals.cases import Case  # noqa: TC001 - Pydantic reads it at run time
from khoailanggraph_evals.experiment import Variant  # noqa: TC001 - as above
from khoailanggraph_evals.model import DataModel

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping
    from pathlib import Path

RESULTS = "results"


class CodeVersion(DataModel):
    """The code that ran. `tree` names the content of the backend, so a commit that changes only
    documents leaves it the same; `is_dirty` says that uncommitted changes of it ran too."""

    commit: str
    tree: str
    is_dirty: bool


class Job(DataModel):
    """One run of one case, as the runner hands it to the process that does it."""

    variant_name: str
    variant: Variant
    case: Case
    repeat: int
    max_steps: int
    max_run_cost_usd: float
    code: CodeVersion
    uses_fake_models: bool = False

    @property
    def label(self) -> str:
        """The name of the run in what is printed."""
        return f"{self.variant_name} {self.case.id} #{self.repeat}"


class RunError(DataModel):
    """Why the last run of the workflow did not succeed."""

    code: str
    message: str
    stage: str


class Record(DataModel):
    """The outcome of a job. It is written last, so a folder with a record is complete."""

    job: Job
    status: Literal["succeeded", "failed"]
    error: RunError | None
    cost_usd: float
    duration_s: float
    started_at: str
    # The reviews that the case answered, with the option and the feedback that were given.
    reviews: list[dict[str, Any]]


@dataclass(frozen=True)
class RunFolder:
    """The folder of one run."""

    path: Path

    @classmethod
    def of(cls, experiment: Path, job: Job) -> RunFolder:
        """The folder of a job in the folder of its experiment."""
        return cls(experiment / RESULTS / job.variant_name / job.case.id / f"r{job.repeat}")

    @property
    def job_file(self) -> Path:
        """The job, for the process that does it."""
        return self.path / "job.json"

    @property
    def record_file(self) -> Path:
        """The outcome."""
        return self.path / "record.json"

    @property
    def project_file(self) -> Path:
        """The project as the API gives it after the last run."""
        return self.path / "project.json"

    @property
    def trace_file(self) -> Path:
        """The spans, one per line."""
        return self.path / "trace.jsonl"

    @property
    def log_file(self) -> Path:
        """What the process wrote while it ran."""
        return self.path / "process.log"

    @property
    def database_file(self) -> Path:
        """The database of the run."""
        return self.path / "project.db"

    def record(self) -> Record | None:
        """The outcome, or None when the run has not ended."""
        if not self.record_file.exists():
            return None
        return Record.model_validate_json(self.record_file.read_text("utf-8"))

    def project(self) -> Mapping[str, Any]:
        """The project after the last run."""
        content: dict[str, Any] = json.loads(self.project_file.read_text("utf-8"))
        return content

    def spans(self) -> list[Mapping[str, Any]]:
        """The spans of every run of the project, in the order they ended."""
        with self.trace_file.open(encoding="utf-8") as lines:
            return [json.loads(line) for line in lines]


def recorded_runs(experiment: Path) -> Iterator[tuple[RunFolder, Record]]:
    """Every run of the experiment that has ended."""
    for path in sorted((experiment / RESULTS).glob("*/*/r*")):
        folder = RunFolder(path)
        record = folder.record()
        if record is not None:
            yield folder, record
