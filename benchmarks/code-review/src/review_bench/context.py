"""Ce que voit le relecteur : PROTOCOL.md § 4, mode « contexte fixe ».

La même entrée, octet pour octet, pour tous les modèles. L'id de la PR n'y est pas : il peut
trahir la nature du cas.
"""

import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from review_bench.dataset import IGNORED, PullRequest
from review_bench.diff import added_lines


@contextmanager
def materialized(diff: str, fixture: Path) -> Iterator[Path]:
    """Le dépôt après la PR, dans une copie neuve."""
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder) / fixture.name
        shutil.copytree(fixture, work, ignore=shutil.ignore_patterns(*IGNORED))
        subprocess.run(
            ["git", "apply", "--whitespace=nowarn", "-"],
            cwd=work,
            input=diff,
            check=True,
            capture_output=True,
            text=True,
        )
        yield work


def _numbered(text: str) -> str:
    return "\n".join(f"{number:4} {line}" for number, line in enumerate(text.splitlines(), 1))


def build_input(pr: PullRequest, fixture: Path, *, architecture: bool = True) -> str:
    """`architecture=False` : la condition où le relecteur doit deviner les conventions."""
    with materialized(pr.diff, fixture) as head:
        tree = sorted(p.relative_to(head).as_posix() for p in head.rglob("*") if p.is_file())
        touched = {path for path in added_lines(pr.diff) if (head / path).is_file()}
        shown = [path for path in tree if path in touched or path.startswith("src/")]
        files = "\n\n".join(
            f"### {path}\n```\n{_numbered((head / path).read_text(encoding='utf-8'))}\n```"
            for path in shown
        )
        rules = (head / "ARCHITECTURE.md").read_text(encoding="utf-8").strip()
    if not architecture:
        tree.remove("ARCHITECTURE.md")
    return "\n\n".join(
        [
            f"# Pull request: {pr.title}\n\n{pr.description}",
            *([f"# ARCHITECTURE.md\n\n{rules}"] if architecture else []),
            "# Repository files\n\n" + "\n".join(tree),
            f"# Diff\n\n```diff\n{pr.diff.rstrip()}\n```",
            f"# Source code and changed files after the change, with line numbers\n\n{files}",
        ]
    )
