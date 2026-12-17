"""Tri par risque : cette livraison a-t-elle besoin d'un humain ?

Des règles fixes, jamais un modèle : la taille, les chemins sensibles, l'absence de test
ajouté. Un risque élevé n'est pas un échec, c'est un humain requis. Dans le doute (revue
absente, reçu ancien, revue d'une autre livraison), un humain est requis aussi.

L'outil ne merge rien : il dit seulement où l'attention humaine doit aller.
"""

from pathlib import Path, PurePosixPath
from typing import Any

from software_factory.config import Config
from software_factory.git import changed_lines

MIN_MUTATION_SCORE = 0.6
LOCK_FILES = (
    "**/*.lock",
    "**/package-lock.json",
    "**/pnpm-lock.yaml",
    "**/gradle.lockfile",
    "**/go.sum",
)
SENSITIVE_PATHS = {
    "contrôles et livraison": (
        "factory.toml",
        ".github/**",
        ".gitlab-ci.yml",
        "**/action.yml",
        "**/action.yaml",
    ),
    "consignes d'agent": ("**/AGENTS.md", "**/CLAUDE.md", "**/.claude/**", "**/.cursor/**"),
    "dépendances": (
        *LOCK_FILES,
        "**/pyproject.toml",
        "**/requirements*.txt",
        "**/package.json",
        "**/pom.xml",
        "**/*.gradle",
        "**/*.gradle.kts",
        "**/go.mod",
        "**/Cargo.toml",
    ),
    "infrastructure": (
        "**/Dockerfile*",
        "**/*compose*.yml",
        "**/*compose*.yaml",
        "**/*.tf",
        "**/infra/**",
        "**/k8s/**",
        "**/helm/**",
    ),
    "base de données": ("**/migrations/**", "**/*.sql"),
    "accès et secrets": ("**/auth/**", "**/security/**", "**/.env*", "**/*.pem", "**/*.key"),
    "configuration git": ("**/.gitattributes", "**/.gitmodules"),
}
DOCUMENTATION = ("**/*.md", "**/*.txt", "**/*.rst", "**/*.adoc", "docs/**")


def matches(path: str, patterns: tuple[str, ...]) -> bool:
    return any(PurePosixPath(path).full_match(pattern) for pattern in patterns)


def _sensitivity(path: str, config: Config) -> str | None:
    groups = SENSITIVE_PATHS | {"règle du produit": config.human_paths}
    return next((name for name, patterns in groups.items() if matches(path, patterns)), None)


def assess_change(repository: Path, base: str, head: str, config: Config) -> dict[str, Any]:
    """Le risque du changement lui-même, scellé dans le reçu."""
    reasons: list[dict[str, str]] = []
    total = 0
    code_changed = tests_added = False
    files = changed_lines(repository, base, head)
    if not files:
        detail = "la livraison ne change aucun fichier"
        reasons.append({"rule": "empty-change", "path": "", "detail": detail})
    for path, lines in files.items():
        if sensitivity := _sensitivity(path, config):
            reasons.append({"rule": "sensitive-path", "path": path, "detail": sensitivity})
        if matches(path, LOCK_FILES):
            continue
        if lines is None:
            detail = "fichier binaire : le diff ne se lit pas"
            reasons.append({"rule": "unreadable-change", "path": path, "detail": detail})
            continue
        added, deleted = lines
        total += added + deleted
        if config.is_test_file(path):
            tests_added = tests_added or added > 0
        elif not matches(path, DOCUMENTATION):
            code_changed = True
    if total > config.max_changed_lines:
        detail = f"{total} lignes changées, limite {config.max_changed_lines}"
        reasons.append({"rule": "too-large", "path": "", "detail": detail})
    if code_changed and not tests_added:
        detail = "du code change, aucune ligne de test n'est ajoutée"
        reasons.append({"rule": "untested-change", "path": "", "detail": detail})
    return {"level": "high" if reasons else "low", "changed_lines": total, "reasons": reasons}


def judge_mutation(risk: dict[str, Any], mutation: dict[str, Any]) -> dict[str, Any]:
    """Ajoute au risque ce que la mutation dit des tests."""
    reasons = list(risk["reasons"])
    if mutation["status"] == "not-measurable":
        detail = "les tests échouent avant même qu'on casse le code"
        reasons.append({"rule": "mutation-not-measurable", "path": "", "detail": detail})
    if mutation.get("undo_caught") is False:
        detail = "les tests passent aussi quand on défait tout le changement"
        reasons.append({"rule": "change-not-tested", "path": "", "detail": detail})
    total, killed = mutation.get("total", 0), mutation.get("killed", 0)
    if total and killed / total < MIN_MUTATION_SCORE:
        detail = f"{total - killed} mutants sur {total} survivent aux tests"
        reasons.append({"rule": "weak-tests", "path": "", "detail": detail})
    return risk | {"level": "high" if reasons else "low", "reasons": reasons}


def triage(receipt: dict[str, Any], review: dict[str, Any] | None) -> dict[str, Any]:
    """Un humain est-il requis ? Non seulement si tout est vérifié, à faible risque et jugé."""
    body = receipt["body"]
    reasons: list[dict[str, str]] = []

    def call_human(rule: str, detail: str) -> None:
        reasons.append({"rule": rule, "path": "", "detail": detail})

    if body.get("verdict") != "VERIFIED":
        call_human("not-verified", f"verdict {body.get('verdict')}")
    if "risk" not in body:
        call_human("risk-not-assessed", "reçu produit par une version sans tri par risque")
    elif body["risk"]["level"] != "low":
        reasons.extend(body["risk"]["reasons"])

    judged = any(c["name"] == "heldout" and c["outcome"] == "pass" for c in body.get("checks", []))
    if review is not None:
        if review.get("receipt_id") != receipt["id"]:
            call_human("review-of-another-delivery", "la revue porte sur un autre reçu")
        elif review.get("decision") != "APPROVED":
            call_human("review-not-approved", f"décision {review.get('decision')}")
        elif not review.get("warnings"):
            judged = True
    if not judged:
        detail = "ni tests cachés réussis, ni revue approuvée d'un autre fournisseur"
        call_human("task-not-judged", detail)
    return {"human_required": bool(reasons), "reasons": reasons}
