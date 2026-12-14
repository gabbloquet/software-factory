"""Configuration d'un produit : `factory.toml`, lue dans le commit de base.

Lire la config dans la base, et non dans le code livré, empêche l'agent d'affaiblir
les contrôles qui le jugent (remplacer la commande de test par `true`, par exemple).
"""

import subprocess
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

CONFIG_FILE = "factory.toml"
DEFAULT_TEST_PATHS = ("tests/**", "**/test_*.py", "**/*_test.py", "**/conftest.py")


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    test_command: str
    test_paths: tuple[str, ...] = DEFAULT_TEST_PATHS
    gates: dict[str, str] = field(default_factory=dict)
    timeout_seconds: int = 600

    def is_test_file(self, path: str) -> bool:
        candidate = PurePosixPath(path)
        return any(candidate.full_match(pattern) for pattern in self.test_paths)


def load_config_from_commit(repository: Path, commit: str) -> Config:
    shown = subprocess.run(
        ["git", "show", f"{commit}:{CONFIG_FILE}"],
        cwd=repository,
        capture_output=True,
        text=True,
    )
    if shown.returncode != 0:
        raise ConfigError(f"{CONFIG_FILE} absent du commit {commit}")
    data = tomllib.loads(shown.stdout)
    tests = data.get("tests", {})
    if "command" not in tests:
        raise ConfigError(f"{CONFIG_FILE} : tests.command manquant")
    return Config(
        test_command=tests["command"],
        test_paths=tuple(tests.get("paths", DEFAULT_TEST_PATHS)),
        gates=dict(data.get("gates", {})),
        timeout_seconds=int(tests.get("timeout_seconds", 600)),
    )
