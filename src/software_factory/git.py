"""Appels à git insensibles à ce que le code livré peut configurer.

Un `.gitattributes` livré par l'agent peut masquer un fichier d'une archive
(`export-ignore`) ou vider un diff (`-diff`). Les attributs sont donc lus dans un arbre
vide, et les pilotes de diff externes sont coupés.
"""

import re
import subprocess
from pathlib import Path

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
HUNK = re.compile(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@")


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


def changed_lines(repository: Path, base: str, head: str) -> dict[str, tuple[int, int] | None]:
    """Lignes ajoutées et retirées par fichier ; None quand git n'y voit pas du texte."""
    lines: dict[str, tuple[int, int] | None] = {}
    for entry in diff(repository, base, head, "--numstat", "-z").split("\0"):
        if entry:
            added, deleted, path = entry.split("\t", 2)
            lines[path] = None if added == "-" else (int(added), int(deleted))
    return lines


def added_line_numbers(repository: Path, base: str, head: str) -> dict[str, set[int]]:
    """Numéros, dans le code livré, des lignes ajoutées ou réécrites de chaque fichier."""
    numbers: dict[str, set[int]] = {}
    current = ""
    for line in diff(repository, base, head, "-U0").split("\n"):
        if line.startswith("+++ "):
            current = line[6:].rstrip("\t") if line.startswith("+++ b/") else ""
        elif current and (hunk := HUNK.match(line)):
            start, count = int(hunk[1]), int(hunk[2] or 1)
            numbers.setdefault(current, set()).update(range(start, start + count))
    return numbers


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
