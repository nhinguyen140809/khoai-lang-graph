"""The judge and the measures, with a scripted judge and made-up vectors."""

import json

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")

from khoailanggraph_research import judge, measures, statistics  # noqa: E402
from khoailanggraph_research.scenarios import load_scenarios  # noqa: E402


def _record(method, scenario, repeat=0):
    requirement = {
        "title": "Booking",
        "statement": f"{method} {scenario} {repeat}",
        "type": "functional",
        "priority": "must",
        "acceptance_criteria": [],
    }
    story = {
        "title": "Book",
        "as_a": "a student",
        "i_want": "to book",
        "so_that": "I learn",
        "priority": "must",
        "acceptance_criteria": [],
    }
    return {
        "method": method,
        "scenario": scenario,
        "repeat": repeat,
        "status": "succeeded",
        "duration_ms": 1000,
        "usage": {"cost_usd": 1.0, "input_tokens": 1, "output_tokens": 1},
        "package": {
            "requirements": [requirement, requirement],
            "stories": [story],
            "personas": [],
            "interviews": {},
        },
    }


def _scripted(role, model, meter, schema, *_prompts):
    meter.record_call(role, model, dict.fromkeys(meter.total, 0))
    if schema is judge.Addressed:
        return judge.Addressed(types=["student", "a made-up type"], latent_needs=[1, 9])

    def fill(model_class):
        return {
            name: fill(field.annotation) if hasattr(field.annotation, "model_fields") else 4
            for name, field in model_class.model_fields.items()
        }

    return schema.model_validate(fill(schema))


def test_the_judge_rates_every_run_and_the_measures_read_it(tmp_path, monkeypatch):
    monkeypatch.setattr(judge, "ask", _scripted)
    scenarios = list(load_scenarios())[:4]
    (tmp_path / "results").mkdir()
    for method in ("khoailanggraph", "zero_shot"):
        for scenario in scenarios:
            record = _record(method, scenario)
            path = tmp_path / "results" / f"{method}-{scenario}-r0.json"
            path.write_text(json.dumps(record), "utf-8")

    judge.judge_experiment(tmp_path, "openai:judge")
    rating = json.loads((tmp_path / "judge" / f"zero_shot-{scenarios[0]}-r0.json").read_text())
    assert len(rating["package"]) == 7
    assert list(rating["requirement"]) == ["R1", "R2"]
    assert len(rating["user_story"]["U1"]) == 6
    assert rating["latent_needs"] == 1  # there is no requirement 9
    assert "0 ratings" in judge.judge_experiment(tmp_path, "openai:judge")

    measures.measure([tmp_path], tmp_path / "measures", lambda texts: np.eye(len(texts), 5) + 0.1)
    table = (tmp_path / "measures/comparisons.csv").read_text("utf-8-sig")
    assert "judge_requirement_necessary" in table


def test_the_diversity_measures():
    same = np.ones((4, 8))
    assert statistics.distinct(same) == [0]
    assert statistics.vendi(same) == pytest.approx(1)
    assert statistics.vendi(np.eye(4)) == pytest.approx(4)
    assert statistics.mdc(same) == 0
    assert statistics.chv(same) == 0
    cube = [[x, y, z, 0] for x in (0, 1) for y in (0, 1) for z in (0, 1)]
    assert statistics.chv(cube) == pytest.approx(1)


def test_the_statistics_agree_with_known_values():
    # Two raters who always agree, and two who are opposite.
    assert statistics.krippendorff_ordinal([[1, 1], [3, 3], [5, 5]]) == pytest.approx(1)
    assert statistics.krippendorff_ordinal([[1, 5], [5, 1]]) < 0
    assert statistics.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    test = statistics.paired_test([2, 3, 4, 5, 6, 7], [1, 1, 1, 1, 1, 1])
    assert test["rank_biserial"] == 1
    assert test["p"] == pytest.approx(0.03125)


def test_a_requirement_is_traceable_when_its_links_reach_a_document():
    items = [
        {"item_id": key, "kind": kind, "review_status": "draft"}
        for key, kind in (
            ("a", "spec_requirement"),
            ("b", "spec_requirement"),
            ("p", "persona"),
            ("o", "stakeholder_observation"),
            ("d", "source_document"),
        )
    ]
    links = [
        {"source_id": source, "target_id": target, "link_type": "derived_from"}
        for source, target in (("a", "p"), ("p", "o"), ("o", "d"))
    ]
    assert statistics.traceable_share({"items": items, "links": links}) == 0.5
