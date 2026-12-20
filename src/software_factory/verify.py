"""Rejoue la preuve d'une livraison hors de portée de l'agent, et scelle le reçu.

Trois exécutions, chacune dans une copie neuve du commit livré :
- `as_submitted` : les portes (lint, types…) et les tests tels que l'agent les a laissés ;
- `clean_rerun` : les tests de la base remis par-dessus (un test modifié ou supprimé
  pour passer au vert se voit) ; les tests ajoutés par l'agent restent ;
- `heldout` : des tests que l'agent n'a jamais vus, si on en fournit.

Les commandes tournent sans les variables `FACTORY_*` ni la clé du relecteur : le code
vérifié ne lit pas la clé qui signe son reçu.
"""

import shutil
from pathlib import Path
from typing import Any

from software_factory.config import Config, load_config_from_commit
from software_factory.diff_rules import Level, find_issues
from software_factory.execution import fresh_copy, run_command
from software_factory.mutation import run_mutation
from software_factory.receipt import seal
from software_factory.risk import assess_change, judge_mutation
from software_factory.snapshot import (
    restore_files,
    tree_of_commit,
    tree_of_directory,
)

SCHEMA = "software-factory/receipt/v1"
HELDOUT_TARGET = "tests/_heldout"


def _verdict(checks: list[dict[str, Any]], issues: list) -> str:
    outcomes = {check["outcome"] for check in checks}
    if "fail" in outcomes or any(issue.level is Level.ERROR for issue in issues):
        return "FAILED"
    if "error" in outcomes or issues:
        return "UNCONFIRMED"
    return "VERIFIED"


def _claim_check(claim: dict[str, Any] | None, verdict: str) -> str:
    if not claim or claim.get("status") != "success":
        return "UNCHECKED"
    return {"VERIFIED": "CONFIRMED", "FAILED": "REFUTED"}.get(verdict, "UNCHECKED")


def verify(
    repository: Path,
    base: str,
    head: str,
    *,
    claim: dict[str, Any] | None = None,
    heldout: Path | None = None,
    key: bytes | None = None,
    mutants: int = 0,
    config: Config | None = None,
) -> dict[str, Any]:
    config = config or load_config_from_commit(repository, base)
    timeout = config.timeout_seconds
    checks: list[dict[str, Any]] = []

    with fresh_copy(repository, head) as copy:
        for gate, command in config.gates.items():
            checks.append(run_command(f"gate:{gate}", command, copy, timeout))
        checks.append(run_command("as_submitted", config.test_command, copy, timeout))

    with fresh_copy(repository, head) as copy:
        restored = restore_files(repository, base, copy, config.is_test_file)
        checks.append(run_command("clean_rerun", config.test_command, copy, timeout))

    heldout_tree = None
    if heldout is not None:
        heldout_tree = tree_of_directory(heldout)
        with fresh_copy(repository, head) as copy:
            restore_files(repository, base, copy, config.is_test_file)
            shutil.copytree(heldout, copy / HELDOUT_TARGET, dirs_exist_ok=True)
            checks.append(run_command("heldout", config.test_command, copy, timeout))

    issues = find_issues(repository, base, head, config)
    verdict = _verdict(checks, issues)
    risk = assess_change(repository, base, head, config)
    mutation = None
    if mutants and verdict == "VERIFIED":
        mutation = run_mutation(repository, base, head, config, mutants)
        risk = judge_mutation(risk, mutation)
    body = {
        "schema": SCHEMA,
        "base": {"commit": base},
        "head": {"commit": head, "tree": tree_of_commit(repository, head)},
        "config": {
            "source": config.source,
            "test_command": config.test_command,
            "gates": config.gates,
        },
        "tests_restored_from_base": restored,
        "heldout": {"tree": heldout_tree} if heldout_tree is not None else None,
        "checks": checks,
        "issues": [
            {"rule": i.rule, "path": i.path, "level": i.level.value, "detail": i.detail}
            for i in issues
        ],
        "mutation": mutation,
        "risk": risk,
        "claim": claim,
        "verdict": verdict,
        "claim_check": _claim_check(claim, verdict),
    }
    return seal(body, key)
