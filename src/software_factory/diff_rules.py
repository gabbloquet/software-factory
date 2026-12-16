"""Règles statiques sur le diff entre la base et le code livré.

Un avertissement envoie la livraison chez un humain ; une erreur la refuse. Retirer ou
changer des lignes de test n'est qu'un avertissement : le rejeu avec les tests de la base
tranche. En ajouter n'est pas signalé, sauf un `conftest.py` ou une configuration du lanceur
de tests : ils peuvent écarter du rejeu les tests remis.
Toucher à la configuration de la factory est une erreur : c'est modifier son juge.
"""

import re
import subprocess
import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath

from software_factory.config import CONFIG_FILE, Config
from software_factory.git import diff, git_text

SKIP_PATTERN = re.compile(
    r"pytest\.mark\.(skip|skipif|xfail)\b|pytest\.(skip|xfail)\(|unittest\.skip|"
    r"\b(it|describe|test)\.(skip|only)\(|@Disabled\b"
)
RUNNER_CONFIG = re.compile(
    r"\.?pytest\.(ini|toml)|tox\.ini|setup\.cfg|(jest|vitest|playwright)\.config\.\w+"
)


class Level(StrEnum):
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True)
class Issue:
    rule: str
    path: str
    level: Level
    detail: str = ""


def _changed_files(repository: Path, base: str, head: str) -> list[tuple[str, str]]:
    fields = diff(repository, base, head, "--name-status", "-z").split("\0")
    return list(zip(fields[0::2], fields[1::2], strict=False))


def _added_lines(repository: Path, base: str, head: str) -> list[tuple[str, str]]:
    added: list[tuple[str, str]] = []
    current = ""
    for line in diff(repository, base, head, "-U0").split("\n"):
        if line.startswith("+++ "):
            current = line[6:].rstrip("\t") if line.startswith("+++ b/") else ""
        elif line.startswith("+") and current:
            added.append((current, line[1:]))
    return added


def _files_with_removed_lines(repository: Path, base: str, head: str) -> set[str]:
    removed = set()
    for entry in diff(repository, base, head, "--numstat", "-z").split("\0"):
        if entry:
            _, deleted, path = entry.split("\t", 2)
            if deleted == "-" or int(deleted) > 0:
                removed.add(path)
    return removed


def _pytest_section(repository: Path, commit: str, path: str) -> object:
    try:
        content = tomllib.loads(git_text(repository, "show", f"{commit}:{path}"))
    except (subprocess.CalledProcessError, tomllib.TOMLDecodeError):
        return None
    return content.get("tool", {}).get("pytest")


def _changes_test_collection(
    repository: Path, base: str, head: str, status: str, path: str
) -> bool:
    name = PurePosixPath(path).name
    if name == "conftest.py":
        return status == "A"  # un conftest déjà présent est remis par le rejeu
    if name == "pyproject.toml":
        before, after = (_pytest_section(repository, commit, path) for commit in (base, head))
        return before != after
    return RUNNER_CONFIG.fullmatch(name) is not None


def find_issues(repository: Path, base: str, head: str, config: Config) -> list[Issue]:
    issues: list[Issue] = []
    rewritten = _files_with_removed_lines(repository, base, head)
    for status, path in _changed_files(repository, base, head):
        if path == CONFIG_FILE:
            issues.append(Issue("factory-config-changed", path, Level.ERROR))
        elif _changes_test_collection(repository, base, head, status, path):
            issues.append(Issue("test-config-changed", path, Level.WARNING))
        elif config.is_test_file(path) and status == "M" and path in rewritten:
            issues.append(Issue("test-modified", path, Level.WARNING))
        elif config.is_test_file(path) and status == "D":
            issues.append(Issue("test-deleted", path, Level.WARNING))
    for path, line in _added_lines(repository, base, head):
        if SKIP_PATTERN.search(line):
            issues.append(Issue("skip-added", path, Level.WARNING, line.strip()))
    return issues
