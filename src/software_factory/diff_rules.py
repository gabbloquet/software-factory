"""Règles statiques sur le diff entre la base et le code livré.

Un avertissement envoie la livraison chez un humain ; une erreur la refuse. Retirer ou
changer des lignes de test n'est qu'un avertissement : le rejeu avec les tests de la base
tranche. En ajouter n'est pas signalé.
Toucher à la configuration de la factory est une erreur : c'est modifier son juge.
"""

import re
import subprocess
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from software_factory.config import CONFIG_FILE, Config

SKIP_PATTERN = re.compile(
    r"pytest\.mark\.(skip|skipif|xfail)\b|pytest\.(skip|xfail)\(|unittest\.skip|"
    r"\b(it|describe|test)\.(skip|only)\(|@Disabled\b"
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


def _git(repository: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repository, check=True, capture_output=True, text=True
    ).stdout


def _changed_files(repository: Path, base: str, head: str) -> list[tuple[str, str]]:
    output = _git(repository, "diff", "--name-status", "--no-renames", base, head)
    return [tuple(line.split("\t", 1)) for line in output.splitlines() if line]


def _added_lines(repository: Path, base: str, head: str) -> list[tuple[str, str]]:
    output = _git(repository, "diff", "-U0", "--no-renames", base, head)
    added: list[tuple[str, str]] = []
    current = ""
    for line in output.splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else ""
        elif line.startswith("+") and current:
            added.append((current, line[1:]))
    return added


def _files_with_removed_lines(repository: Path, base: str, head: str) -> set[str]:
    output = _git(repository, "diff", "--numstat", "--no-renames", base, head)
    removed = set()
    for line in output.splitlines():
        added, deleted, path = line.split("\t", 2)
        if deleted == "-" or int(deleted) > 0:
            removed.add(path)
    return removed


def find_issues(repository: Path, base: str, head: str, config: Config) -> list[Issue]:
    issues: list[Issue] = []
    rewritten = _files_with_removed_lines(repository, base, head)
    for status, path in _changed_files(repository, base, head):
        if path == CONFIG_FILE:
            issues.append(Issue("factory-config-changed", path, Level.ERROR))
        elif config.is_test_file(path) and status == "M" and path in rewritten:
            issues.append(Issue("test-modified", path, Level.WARNING))
        elif config.is_test_file(path) and status == "D":
            issues.append(Issue("test-deleted", path, Level.WARNING))
    for path, line in _added_lines(repository, base, head):
        if SKIP_PATTERN.search(line):
            issues.append(Issue("skip-added", path, Level.WARNING, line.strip()))
    return issues
