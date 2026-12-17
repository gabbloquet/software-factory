"""Lancer une commande du produit dans une copie neuve, sans les secrets de la factory."""

import os
import signal
import subprocess
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from software_factory.snapshot import export_commit

OUTPUT_TAIL = 2000
REVIEWER_KEYS = ("GOOGLE_API_KEY", "GEMINI_API_KEY")


def clean_environment() -> dict[str, str]:
    """L'environnement sans la clé de signature ni celle du relecteur."""
    return {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("FACTORY_") and name not in REVIEWER_KEYS
    }


def run_command(
    name: str, command: str, cwd: Path, timeout: float, extra: Mapping[str, str] | None = None
) -> dict[str, Any]:
    record: dict[str, Any] = {"name": name, "command": command}
    # Une session à part : au bout du délai, on arrête aussi les processus enfants, sinon
    # `uv run pytest` laisserait tourner un pytest bloqué dans une boucle infinie.
    process = subprocess.Popen(
        command,
        shell=True,
        cwd=cwd,
        env=clean_environment() | dict(extra or {}),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        start_new_session=True,
    )
    try:
        output, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        return record | {"exit_code": None, "outcome": "error", "output": f"timeout {timeout:g}s"}
    output = output[-OUTPUT_TAIL:]
    if process.returncode == 127:
        outcome = "error"
    else:
        outcome = "pass" if process.returncode == 0 else "fail"
    return record | {"exit_code": process.returncode, "outcome": outcome, "output": output}


@contextmanager
def fresh_copy(repository: Path, commit: str) -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="factory-") as directory:
        copy = Path(directory) / "work"
        export_commit(repository, commit, copy)
        yield copy
