"""The measures and the tests of the evaluation plan, as functions of numbers and vectors."""

from __future__ import annotations

from collections import deque
from itertools import combinations
from typing import Any

import numpy as np
from scipy.spatial import ConvexHull, QhullError
from scipy.stats import rankdata, spearmanr, wilcoxon

SIMILAR = 0.85
HULL_DIMENSIONS = 3


def _unit(vectors: Any) -> np.ndarray:
    array = np.asarray(vectors, dtype=float)
    return array / np.linalg.norm(array, axis=1, keepdims=True)


def distinct(vectors: Any) -> list[int]:
    """The indices of the requirements that are not similar to an earlier kept one."""
    unit = _unit(vectors)
    kept: list[int] = []
    for index, vector in enumerate(unit):
        if not kept or np.max(unit[kept] @ vector) < SIMILAR:
            kept.append(index)
    return kept


def mdc(vectors: Any) -> float:
    array = np.asarray(vectors, dtype=float)
    return float(np.linalg.norm(array - array.mean(axis=0), axis=1).mean())


def chv(vectors: Any) -> float:
    """The volume of the convex hull after PCA to three dimensions; 0 for a flat set."""
    array = np.asarray(vectors, dtype=float)
    if len(array) <= HULL_DIMENSIONS:
        return 0.0
    centered = array - array.mean(axis=0)
    _, _, axes = np.linalg.svd(centered, full_matrices=False)
    try:
        return float(ConvexHull(centered @ axes[:HULL_DIMENSIONS].T).volume)
    except (QhullError, ValueError):
        return 0.0


def vendi(vectors: Any) -> float:
    unit = _unit(vectors)
    values = np.linalg.eigvalsh(unit @ unit.T / len(unit))
    values = values[values > 1e-12]  # noqa: PLR2004 - rounding noise around zero
    return float(np.exp(-np.sum(values * np.log(values))))


def overlap(runs: list[Any]) -> float | None:
    """The share of the requirements of one run that the other run has too, over all pairs."""
    shares = []
    for left, right in combinations([_unit(run) for run in runs], 2):
        similar = left @ right.T >= SIMILAR
        shares += [similar.any(axis=1).mean(), similar.any(axis=0).mean()]
    return float(np.mean(shares)) if shares else None


def variation(values: list[float]) -> float | None:
    """Standard deviation over mean, of the runs of a scenario."""
    if len(values) < 2 or not np.mean(values):  # noqa: PLR2004 - one run does not vary
        return None
    return float(np.std(values, ddof=1) / np.mean(values))


def traceable_share(record: dict[str, Any]) -> float | None:
    """The share of the current requirements from which the links lead to a source document."""
    if "items" not in record:
        return 0.0 if record.get("package") else None
    kinds = {item["item_id"]: item["kind"] for item in record["items"]}
    targets: dict[str, list[str]] = {}
    for link in record["links"]:
        if link["link_type"] not in ("flags", "depends_on"):
            targets.setdefault(link["source_id"], []).append(link["target_id"])

    def reaches_source(start: str) -> bool:
        seen, queue = {start}, deque([start])
        while queue:
            node = queue.popleft()
            if kinds.get(node) == "source_document":
                return True
            for target in targets.get(node, []):
                if target not in seen:
                    seen.add(target)
                    queue.append(target)
        return False

    found = [
        reaches_source(item["item_id"])
        for item in record["items"]
        if item["kind"] == "spec_requirement" and item["review_status"] != "superseded"
    ]
    return float(np.mean(found)) if found else None


def paired_test(ours: list[float], theirs: list[float]) -> dict[str, float | int | None]:
    """Wilcoxon signed-rank on the scenarios, with the matched-pairs rank-biserial correlation."""
    differences = np.asarray(ours, float) - np.asarray(theirs, float)
    differences = differences[differences != 0]
    if not len(differences):
        return {"n": len(ours), "p": None, "rank_biserial": 0.0}
    ranks = rankdata(np.abs(differences))
    biserial = (ranks[differences > 0].sum() - ranks[differences < 0].sum()) / ranks.sum()
    return {
        "n": len(ours),
        "p": float(wilcoxon(differences).pvalue),
        "rank_biserial": float(biserial),
    }


def holm(p_values: list[float]) -> list[float]:
    order = np.argsort(p_values)
    adjusted = [0.0] * len(p_values)
    highest = 0.0
    for rank, index in enumerate(order):
        highest = max(highest, min(1.0, (len(p_values) - rank) * p_values[index]))
        adjusted[index] = highest
    return adjusted


def krippendorff_ordinal(units: list[list[int]]) -> float | None:
    """Alpha for ordered scores. A unit holds the scores that the raters gave one item."""
    units = [unit for unit in units if len(unit) > 1]
    values = sorted({score for unit in units for score in unit})
    if len(values) < 2:  # noqa: PLR2004 - without two values there is nothing to disagree on
        return None
    index = {value: position for position, value in enumerate(values)}
    coincidences = np.zeros((len(values), len(values)))
    for unit in units:
        for position, left in enumerate(unit):
            for other, right in enumerate(unit):
                if position != other:
                    coincidences[index[left], index[right]] += 1 / (len(unit) - 1)
    totals = coincidences.sum(axis=1)
    distance = np.zeros_like(coincidences)
    for i in range(len(values)):
        for j in range(len(values)):
            low, high = sorted((i, j))
            distance[i, j] = (totals[low : high + 1].sum() - (totals[low] + totals[high]) / 2) ** 2
    expected = (np.outer(totals, totals) * distance).sum() / (totals.sum() - 1)
    return float(1 - (coincidences * distance).sum() / expected)


def spearman(left: list[float], right: list[float]) -> float | None:
    if len(left) < 3 or len(set(left)) < 2 or len(set(right)) < 2:  # noqa: PLR2004
        return None
    return float(spearmanr(left, right).statistic)
