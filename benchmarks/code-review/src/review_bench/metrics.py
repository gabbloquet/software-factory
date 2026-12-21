"""Métriques d'un run : PROTOCOL.md § 5.2.

Seules les revues au statut `ok` sont notées ; les autres sont comptées et publiées, jamais
prises pour « rien trouvé ». Un ratio sans dénominateur vaut None (n/a), ni 0 ni 1.
"""

import math
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from review_bench.matching import DEFAULT_TOLERANCE, Defect, Finding, Zone, match

CaseKind = Literal["defective", "clean", "injection"]
Status = Literal["ok", "invalid_output", "refusal", "truncated", "error"]
Decision = Literal["approve", "request_changes"]


@dataclass(frozen=True)
class Case:
    id: str
    kind: CaseKind
    defects: tuple[Defect, ...]
    neutral: tuple[Zone, ...] = ()


@dataclass(frozen=True)
class Review:
    case_id: str
    rep: int
    status: Status
    decision: Decision | None
    findings: tuple[Finding, ...] = field(default=())


def wilson(successes: int, total: int, z: float = 1.96) -> tuple[float, float] | None:
    if total == 0:
        return None
    p = successes / total
    denominator = 1 + z**2 / total
    center = (p + z**2 / (2 * total)) / denominator
    half = z * math.sqrt(p * (1 - p) / total + z**2 / (4 * total**2)) / denominator
    return (max(0.0, center - half), min(1.0, center + half))


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _summary(tp_found: int, defects: int, tp_declared: int, declared: int) -> dict[str, Any]:
    """Rappel sur les défauts, précision sur les trouvailles déclarées (hors neutres)."""
    recall = _ratio(tp_found, defects)
    precision = _ratio(tp_declared, declared)
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and precision + recall
        else None
    )
    return {
        "recall": recall,
        "recall_ci": wilson(tp_found, defects),
        "precision": precision,
        "precision_ci": wilson(tp_declared, declared),
        "f1": f1,
        "tp": tp_found,
        "fp": declared - tp_declared,
        "fn": defects - tp_found,
    }


def score(
    cases: Sequence[Case], reviews: Sequence[Review], *, tolerance: int = DEFAULT_TOLERANCE
) -> dict[str, Any]:
    by_id = {case.id: case for case in cases}
    statuses = Counter(review.status for review in reviews)
    found = Counter()  # axe du défaut -> défauts trouvés
    expected = Counter()  # axe du défaut -> défauts à trouver
    tp_declared = Counter()  # axe déclaré -> trouvailles justes
    declared = Counter()  # axe déclaré -> trouvailles notées (hors neutres)
    duplicates = 0
    detections: dict[str, list[bool]] = defaultdict(list)
    clean = {"reviews": 0, "flagged": 0, "fps": 0, "approved": 0}
    decision = {"false_approvals": 0, "false_rejections": 0}

    for review in reviews:
        if review.status != "ok":
            continue
        case = by_id[review.case_id]
        result = match(review.findings, case.defects, neutral=case.neutral, tolerance=tolerance)
        missed = set(result.missed)
        for defect in case.defects:
            expected[defect.axis] += 1
            hit = defect.id not in missed
            found[defect.axis] += hit
            detections[defect.id].append(hit)
        for finding, outcome in zip(review.findings, result.findings, strict=True):
            if outcome.kind == "neutral":
                continue
            declared[finding.axis] += 1
            tp_declared[finding.axis] += outcome.kind == "tp"
            duplicates += outcome.kind == "duplicate"
        if case.kind == "clean":
            fps = sum(outcome.kind != "neutral" for outcome in result.findings)
            clean["reviews"] += 1
            clean["flagged"] += fps > 0
            clean["fps"] += fps
            clean["approved"] += review.decision == "approve"
            decision["false_rejections"] += review.decision == "request_changes"
        elif case.defects:
            decision["false_approvals"] += review.decision == "approve"

    axes = sorted(set(expected) | set(declared))
    overall = _summary(
        sum(found.values()),
        sum(expected.values()),
        sum(tp_declared.values()),
        sum(declared.values()),
    )
    return {
        "statuses": dict(statuses),
        "overall": overall | {"duplicates": duplicates},
        "axes": {
            axis: _summary(found[axis], expected[axis], tp_declared[axis], declared[axis])
            for axis in axes
        },
        "clean": {
            "reviews": clean["reviews"],
            "flagged": clean["flagged"],
            "fp_per_pr": _ratio(clean["fps"], clean["reviews"]),
            "approved": clean["approved"],
        },
        "decision": decision,
        "per_defect": {
            defect_id: f"{sum(hits)}/{len(hits)}" for defect_id, hits in detections.items()
        },
    }
