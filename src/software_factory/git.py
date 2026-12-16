"""Appels à git insensibles à ce que le code livré peut configurer.

Un `.gitattributes` livré par l'agent peut masquer un fichier d'une archive
(`export-ignore`) ou vider un diff (`-diff`). Les attributs sont donc lus dans un arbre
vide, et les pilotes de diff externes sont coupés.
"""

import subprocess
from pathlib import Path

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def git_bytes(repository: Path, *args: str, stdin: bytes | None = None) -> bytes:
    return subprocess.run(
        ["git", f"--attr-source={EMPTY_TREE}", *args],
        cwd=repository,
        check=True,
        capture_output=True,
        input=stdin,
    ).stdout


def git_text(repository: Path, *args: str) -> str:
    return git_bytes(repository, *args).decode(errors="replace")


def diff(repository: Path, base: str, head: str, *options: str) -> str:
    return git_text(
        repository,
        "-c",
        "core.quotePath=false",
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        *options,
        base,
        head,
    )
