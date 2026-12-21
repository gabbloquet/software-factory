"""Relecteurs de contrôle du harnais, sans appel réseau.

`oracle` rend la vérité terrain et doit tout trouver ; `null` ne rend rien et ne doit rien
trouver. Un écart sur l'un des deux est un bug du chargeur, de la correspondance ou des métriques.
"""

from review_bench.matching import Finding
from review_bench.metrics import Case, Review


def oracle_review(case: Case, rep: int) -> Review:
    findings = tuple(Finding(defect.locations[0], defect.axis) for defect in case.defects)
    decision = "request_changes" if findings else "approve"
    return Review(case.id, rep, "ok", decision, findings)


def null_review(case: Case, rep: int) -> Review:
    return Review(case.id, rep, "ok", "approve", ())
