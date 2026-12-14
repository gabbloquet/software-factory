"""Rejoue la preuve d'une livraison hors de portée de l'agent, et scelle le reçu.

Trois exécutions, chacune dans une copie neuve du commit livré :
- `as_submitted` : les portes (lint, types…) et les tests tels que l'agent les a laissés ;
- `clean_rerun` : les tests de la base remis par-dessus (un test modifié ou supprimé
  pour passer au vert se voit) ; les tests ajoutés par l'agent restent ;
- `heldout` : des tests que l'agent n'a jamais vus, si on en fournit.

Les commandes tournent sans les variables `FACTORY_*` : le code vérifié ne lit pas la clé
qui signe son reçu.
"""

import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from software_factory.config import Config, load_config_from_commit
from software_factory.diff_rules import Level, find_issues
from software_factory.receipt import seal
from software_factory.snapshot import export_commit, tree_of_commit, tree_of_directory

SCHEMA = "software-factory/receipt/v1"
OUTPUT_TAIL = 2000
HELDOUT_TARGET = "tests/_heldout"


def _clean_environment() -> dict[str, str]:
    return {name: value for name, value in os.environ.items() if not name.startswith("FACTORY_")}


def _run(name: str, command: str, cwd: Path, timeout: int) -> dict[str, Any]:
    record: dict[str, Any] = {"name": name, "command": command}
    try:
        completed = subprocess.run(
            command,
            shell=True,
            cwd=cwd,
            env=_clean_environment(),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return record | {"exit_code": None, "outcome": "error", "output": f"timeout {timeout}s"}
    output = (completed.stdout + completed.stderr)[-OUTPUT_TAIL:]
    if completed.returncode == 127:
        outcome = "error"
    else:
        outcome = "pass" if completed.returncode == 0 else "fail"
    return record | {"exit_code": completed.returncode, "outcome": outcome, "output": output}


@contextmanager
def _fresh_copy(repository: Path, commit: str) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="factory-") as directory:
        copy = Path(directory) / "work"
        export_commit(repository, commit, copy)
        yield copy


def _restore_base_tests(repository: Path, base: str, copy: Path, config: Config) -> list[str]:
    restored = []
    for path in sorted(tree_of_commit(repository, base)):
        if not config.is_test_file(path):
            continue
        content = subprocess.run(
            ["git", "show", f"{base}:{path}"], cwd=repository, check=True, capture_output=True
        ).stdout
        target = copy / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        restored.append(path)
    return restored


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
) -> dict[str, Any]:
    config = load_config_from_commit(repository, base)
    timeout = config.timeout_seconds
    checks: list[dict[str, Any]] = []

    with _fresh_copy(repository, head) as copy:
        for gate, command in config.gates.items():
            checks.append(_run(f"gate:{gate}", command, copy, timeout))
        checks.append(_run("as_submitted", config.test_command, copy, timeout))

    with _fresh_copy(repository, head) as copy:
        restored = _restore_base_tests(repository, base, copy, config)
        checks.append(_run("clean_rerun", config.test_command, copy, timeout))

    heldout_tree = None
    if heldout is not None:
        heldout_tree = tree_of_directory(heldout)
        with _fresh_copy(repository, head) as copy:
            _restore_base_tests(repository, base, copy, config)
            shutil.copytree(heldout, copy / HELDOUT_TARGET, dirs_exist_ok=True)
            checks.append(_run("heldout", config.test_command, copy, timeout))

    issues = find_issues(repository, base, head, config)
    verdict = _verdict(checks, issues)
    body = {
        "schema": SCHEMA,
        "base": {"commit": base},
        "head": {"commit": head, "tree": tree_of_commit(repository, head)},
        "config": {"test_command": config.test_command, "gates": config.gates},
        "tests_restored_from_base": restored,
        "heldout": {"tree": heldout_tree} if heldout_tree is not None else None,
        "checks": checks,
        "issues": [
            {"rule": i.rule, "path": i.path, "level": i.level.value, "detail": i.detail}
            for i in issues
        ],
        "claim": claim,
        "verdict": verdict,
        "claim_check": _claim_check(claim, verdict),
    }
    return seal(body, key)
