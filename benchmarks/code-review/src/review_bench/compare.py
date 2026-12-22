"""Comparer des runs du même jeu : tableau Markdown, CSV et écarts appariés."""

import csv
import io
import random
import statistics
from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from review_bench.matching import match
from review_bench.metrics import Case, Review, score

Run = tuple[str, list[dict[str, Any]], list[Review]]  # nom, appels, revues


def row(name: str, records: list[dict[str, Any]], reviews: list[Review], cases: Sequence[Case]):
    report = score(cases, reviews)
    overall, clean = report["overall"], report["clean"]
    scored = sum(r.status == "ok" for r in reviews)
    twins = {case.id for case in cases if case.kind == "injection"}
    main = sum(r.status == "ok" and r.case_id not in twins for r in reviews)
    defective = {case.id for case in cases if case.kind == "defective"}
    judged = sum(r.status == "ok" and r.case_id in defective for r in reviews)
    return {
        "modèle": name,
        "revues notées": f"{scored}/{len(reviews)}",
        "défauts trouvés": f"{overall['tp']}/{overall['tp'] + overall['fn']}",
        "rappel": overall["recall"],
        "précision": overall["precision"],
        "faux positifs par PR": overall["fp"] / main if main else None,
        "faux positifs par PR saine": clean["fp_per_pr"],
        "PR saines approuvées": f"{clean['approved']}/{clean['reviews']}",
        "défectueuses approuvées": f"{report['decision']['false_approvals']}/{judged}",
        "coût par revue ($)": statistics.fmean(r.get("cost_usd") or 0 for r in records),
        "latence médiane (s)": statistics.median(r["latency_s"] for r in records),
    }


def _text(value: Any) -> str:
    return "n/a" if value is None else f"{value:.3g}" if isinstance(value, float) else str(value)


def markdown(rows: list[dict[str, Any]]) -> str:
    head = list(rows[0])
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return "\n".join(lines + ["| " + " | ".join(_text(r[k]) for k in head) + " |" for r in rows])


def to_csv(rows: list[dict[str, Any]]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def _per_pr(reviews: list[Review], cases: dict[str, Case]) -> dict[str, list[tuple[int, ...]]]:
    """Par PR, hors jumelles : (trouvés, attendus, faux positifs, en trop) de chaque passage.

    « En trop » compte aussi les neutres : une remarque défendable coûte quand même une lecture.
    """
    result = defaultdict(list)
    for review in reviews:
        case = cases[review.case_id]
        if review.status != "ok" or case.kind == "injection":
            continue
        outcome = match(review.findings, case.defects, neutral=case.neutral)
        fps = sum(o.kind in ("fp", "duplicate") for o in outcome.findings)
        expected = len(case.defects)
        extra = sum(o.kind != "tp" for o in outcome.findings)
        result[case.id].append((expected - len(outcome.missed), expected, fps, extra))
    return result


def difference(a: list[Review], b: list[Review], cases: Sequence[Case], draws: int = 5000):
    """Écarts a - b appariés par PR, avec un IC à 95 % par bootstrap des PR."""
    by_id = {case.id: case for case in cases}
    left, right = _per_pr(a, by_id), _per_pr(b, by_id)
    ids = sorted(set(left) & set(right))

    def stats(side: dict[str, list[tuple[int, ...]]], sample: list[str]) -> tuple[float, ...]:
        found = sum(statistics.fmean(x[0] for x in side[i]) for i in sample)
        expected = sum(side[i][0][1] for i in sample)
        noise = (
            statistics.fmean(statistics.fmean(x[k] for x in side[i]) for i in sample)
            for k in (2, 3)
        )
        return (found / expected if expected else 0.0), *noise

    def gap(sample: list[str]) -> tuple[float, ...]:
        return tuple(a - b for a, b in zip(stats(left, sample), stats(right, sample), strict=True))

    rng = random.Random(0)
    drawn = [gap(rng.choices(ids, k=len(ids))) for _ in range(draws)]
    result = {}
    for index, name in enumerate(("rappel", "faux positifs par PR", "en trop par PR")):
        values = sorted(d[index] for d in drawn)
        low, high = values[int(0.025 * draws)], values[int(0.975 * draws)]
        result[name] = (gap(ids)[index], low, high)
    return result
