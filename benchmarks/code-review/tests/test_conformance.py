"""Le scorer suit la spec : chaque vecteur de conformance donne exactement le résultat attendu."""

import json
from pathlib import Path

import pytest

from review_bench.matching import Defect, Finding, Neutral, Zone, match

SPEC = json.loads(
    (Path(__file__).parents[1] / "spec" / "v1" / "conformance.json").read_text(encoding="utf-8")
)


def _zone(data: dict) -> Zone:
    return Zone(data["file"], *data["lines"])


def _defect(data: dict) -> Defect:
    return Defect(
        id=data["id"],
        locations=tuple(_zone(location) for location in data["locations"]),
        axis=data["axis"],
        also_axes=tuple(data.get("also_axes", ())),
        category=data.get("category"),
    )


def _finding(data: dict) -> Finding:
    return Finding(zone=_zone(data), axis=data["axis"], category=data.get("category"))


def _label(outcome) -> str:
    return f"tp:{outcome.defect_id}" if outcome.kind == "tp" else outcome.kind


@pytest.mark.parametrize("vector", SPEC["vectors"], ids=lambda vector: vector["name"])
def test_vector(vector):
    result = match(
        [_finding(finding) for finding in vector["findings"]],
        [_defect(defect) for defect in vector["defects"]],
        neutral=[
            Neutral(_zone(zone), tuple(zone.get("axes", ()))) for zone in vector.get("neutral", [])
        ],
        tolerance=SPEC["line_tolerance"],
    )
    assert [_label(outcome) for outcome in result.findings] == vector["expected"]["findings"]
    assert list(result.missed) == vector["expected"]["missed"]
