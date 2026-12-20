"""The parts of the harness that need no model: the input of the methods and the rater files."""

import ast
import csv
from pathlib import Path

from khoailanggraph_research import batch, metagpt_prd
from khoailanggraph_research.export import export
from khoailanggraph_research.rubric import load_rubric, sample_numbers
from khoailanggraph_research.scenarios import load_scenarios


def _record(method, scenario, repeat=0, status="succeeded", personas=False):
    requirement = {
        "title": "MARE says",
        "statement": "KhoaiLangGraph shall store a booking.",
        "type": "functional",
        "priority": "must",
        "acceptance_criteria": [],
    }
    story = {
        "title": "Book",
        "as_a": "student",
        "i_want": "to book",
        "so_that": "I meet a mentor",
        "priority": "must",
        "acceptance_criteria": ["Given a slot, when I book, then it is kept"],
    }
    persona = {"name": "Maya", "evidence": ["I cannot reach a mentor"]}
    return {
        "method": method,
        "scenario": scenario,
        "repeat": repeat,
        "status": status,
        "package": {
            "requirements": [requirement] * 12,
            "stories": [story],
            "personas": [persona] if personas else [],
            "interviews": {},
        },
    }


def _rows(path):
    with path.open(encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def test_no_method_receives_what_only_the_scoring_reads():
    scenarios = load_scenarios()
    assert len(scenarios) == 8
    for scenario in scenarios.values():
        # The list of expected types is never written; its words may occur in the idea itself.
        assert "Stakeholders:" not in scenario.brief
        assert not any(
            "_" in str(kind) and kind in scenario.brief for kind in scenario.scoring["stakeholders"]
        )
        for name in ("known_unknowns", "evidence"):
            for value in scenario.scoring[name] or []:
                assert str(value) not in scenario.brief
        assert "Ambiguity" not in scenario.brief


def test_the_rubric_has_the_24_criteria_of_the_report():
    assert [len(criteria) for criteria in load_rubric().values()] == [7, 5, 6, 6]


def test_rater_files_hide_the_method_and_cover_every_package_twice(tmp_path):
    briefs = {key: scenario.brief for key, scenario in load_scenarios().items()}
    records = [
        _record(method, scenario, personas=method == "khoailanggraph")
        for scenario in briefs
        for method in ("khoailanggraph", "zero_shot")
    ]
    records.append(_record("iredev", "hr_onboarding", status="failed"))
    export(records, briefs, tmp_path, raters=4)

    packages = list((tmp_path / "raters/packages").glob("*.md"))
    assert len(packages) == 16
    for path in packages:
        text = path.read_text("utf-8").lower()
        assert not any(word in text for word in ("khoailanggraph", "mare says", "zero_shot"))
    rated: dict[str, set[int]] = {}
    for rater in range(1, 5):
        rows = _rows(tmp_path / f"raters/rater-{rater}-scores.csv")
        for row in rows:
            rated.setdefault(row["package"], set()).add(rater)
        assert len({row["package"] for row in rows}) == 8  # both packages of four scenarios
    assert all(len(raters) == 2 for raters in rated.values())
    assert len(rated) == 16


def test_a_long_package_is_rated_on_a_sample_of_ten(tmp_path):
    scenario = load_scenarios()["hr_onboarding"]
    export([_record("zero_shot", scenario.id)], {scenario.id: scenario.brief}, tmp_path, raters=4)
    rows = _rows(tmp_path / "raters/rater-1-scores.csv")
    assert len({row["item"] for row in rows if row["level"] == "requirement"}) == 10
    assert not any(row["level"] == "personas and interviews" for row in rows)


def test_a_batch_resumes_and_stops_before_it_can_pass_its_cost_limit(tmp_path):
    (tmp_path / "config.yaml").write_text(
        "cases: [hr_onboarding, education_feedback]\nrepeats: 2\nmax_total_cost_usd: 10\n"
        "max_run_cost_usd: 4\nmethods:\n  one: {method: zero_shot}\n",
        "utf-8",
    )
    done = []

    def record(folder, scenario, **run):
        path = batch.result_path(folder, run["name"], scenario.id, run["repeat"])
        path.parent.mkdir(exist_ok=True)
        path.write_text('{"usage": {"cost_usd": 3.5}}', "utf-8")
        done.append((scenario.id, run["repeat"]))
        return {"status": "succeeded", "error": None}

    # The limit of the command stops first, then the batch resumes where it stopped.
    assert "3 runs left" in batch.run_batch(tmp_path, limit=1, record=record)
    # After 7 dollars, one more run of up to 4 could pass the limit of 10.
    assert "cost limit after 7.00" in batch.run_batch(tmp_path, record=record)
    assert done == [("education_feedback", 0), ("hr_onboarding", 0)]


def test_the_experiments_of_the_folder_are_valid():
    for name in ("main", "variants"):
        folder = Path(__file__).parents[1] / "experiments" / name
        assert batch.planned(batch.load_experiment(folder))


def test_the_requirements_of_a_prd_are_its_requirement_pool():
    prd = metagpt_prd.Prd.model_construct(
        requirement_pool=[["P0", "Store a booking"], ["P2", "Send a reminder"], ["P1"]]
    )
    found = metagpt_prd.requirements_of(prd)
    assert [(item["priority"], item["statement"]) for item in found] == [
        ("must", "Store a booking"),
        ("could", "Send a reminder"),
    ]


def test_the_same_items_of_a_run_are_always_sampled():
    assert sample_numbers("m-s-r0", "R", 40) == sample_numbers("m-s-r0", "R", 40)
    assert len(sample_numbers("m-s-r0", "R", 4)) == 4


# Who may import whom inside the harness. The judge and the measures read records; they must not
# depend on how a method runs or on the files of the raters.
ALLOWED_IMPORTS = {
    "package": set(),
    "rubric": set(),
    "scenarios": set(),
    "model": set(),
    "statistics": set(),
    "judge": {"model", "package", "rubric", "scenarios"},
    "measures": {"package", "rubric", "statistics"},
    "export": {"package", "rubric", "scenarios"},
    "batch": {"methods", "run", "scenarios"},
}


def test_the_parts_of_the_harness_import_only_what_they_may():
    package = Path(__file__).parents[1] / "src/khoailanggraph_research"
    for name, allowed in ALLOWED_IMPORTS.items():
        tree = ast.parse((package / f"{name}.py").read_text("utf-8"))
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level:
                found |= {node.module} if node.module else {alias.name for alias in node.names}
        assert found <= allowed, f"{name} imports {sorted(found - allowed)}"
