"""Configuration d'un produit : `factory.toml`, lue dans le commit de base.

Lire la config dans la base, et non dans le code livré, empêche l'agent d'affaiblir
les contrôles qui le jugent (remplacer la commande de test par `true`, par exemple).
"""

import hashlib
import subprocess
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from software_factory.agents import AgentError, load_agents

CONFIG_FILE = "factory.toml"
DEFAULT_TEST_PATHS = ("tests/**", "**/test_*.py", "**/*_test.py", "**/conftest.py")
DEFAULT_MAX_CHANGED_LINES = 400


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    test_command: str
    test_paths: tuple[str, ...] = DEFAULT_TEST_PATHS
    gates: dict[str, str] = field(default_factory=dict)
    timeout_seconds: int = 600
    max_changed_lines: int = DEFAULT_MAX_CHANGED_LINES
    human_paths: tuple[str, ...] = ()
    source: str = "commit de base"
    author: str = "claude-code"
    reviewer: str | None = None

    def is_test_file(self, path: str) -> bool:
        candidate = PurePosixPath(path)
        return any(candidate.full_match(pattern) for pattern in self.test_paths)


def _risk(section: dict[str, Any]) -> tuple[int, tuple[str, ...]]:
    """Une règle mal écrite est une erreur : ignorée, elle laisserait croire qu'elle protège."""
    if unknown := set(section) - {"max_changed_lines", "human_paths"}:
        raise ConfigError(f"{CONFIG_FILE} : clé inconnue dans risk : {', '.join(sorted(unknown))}")
    limit = section.get("max_changed_lines", DEFAULT_MAX_CHANGED_LINES)
    if type(limit) is not int or limit < 1:
        raise ConfigError(f"{CONFIG_FILE} : risk.max_changed_lines doit être un entier positif")
    paths = section.get("human_paths", [])
    if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
        raise ConfigError(f"{CONFIG_FILE} : risk.human_paths doit être une liste de motifs")
    return limit, tuple(paths)


def _parse(text: str, source: str) -> Config:
    data = tomllib.loads(text)
    tests = data.get("tests", {})
    if "command" not in tests:
        raise ConfigError(f"{CONFIG_FILE} : tests.command manquant")
    max_changed_lines, human_paths = _risk(data.get("risk", {}))
    try:
        agents = load_agents(data)
    except AgentError as error:
        raise ConfigError(str(error)) from error
    return Config(
        test_command=tests["command"],
        test_paths=tuple(tests.get("paths", DEFAULT_TEST_PATHS)),
        gates=dict(data.get("gates", {})),
        timeout_seconds=int(tests.get("timeout_seconds", 600)),
        max_changed_lines=max_changed_lines,
        human_paths=human_paths,
        source=source,
        author=agents["author"],
        reviewer=agents["reviewer"],
    )


def load_config_file(path: Path) -> Config:
    """Une config donnée par l'humain qui lance l'outil, pour un dépôt qui n'en a pas encore.

    Jamais par l'agent : elle remplacerait le juge. Le reçu en garde le chemin et l'empreinte.
    """
    content = path.read_bytes()
    return _parse(content.decode(), f"fichier {path} sha256:{hashlib.sha256(content).hexdigest()}")


def load_config_from_commit(repository: Path, commit: str) -> Config:
    shown = subprocess.run(
        ["git", "show", f"{commit}:{CONFIG_FILE}"],
        cwd=repository,
        capture_output=True,
        text=True,
    )
    if shown.returncode != 0:
        raise ConfigError(f"{CONFIG_FILE} absent du commit {commit}")
    return _parse(shown.stdout, f"commit de base {commit}")
