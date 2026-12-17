"""La boucle : l'auteur écrit, `verify` rejoue, la revue conteste, l'auteur corrige.

Elle s'arrête sur une livraison vérifiée, un aveu d'échec, un tour sans changement ou le
nombre maximal de tours. Elle ne pousse rien et n'ouvre pas de PR : le résultat est une
branche locale, qu'un humain décide de merger.

L'auteur travaille dans un dossier sans `.git` : pas d'historique où trouver la solution,
pas de remote où pousser. C'est la boucle qui committe, avec un index à elle.
"""

import json
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from software_factory.author import Author
from software_factory.config import Config, load_config_from_commit
from software_factory.execution import clean_environment
from software_factory.git import diff, git_text
from software_factory.review import Reviewer, review_delivery
from software_factory.risk import triage
from software_factory.snapshot import SnapshotError, export_commit
from software_factory.verify import verify

# Traces laissées par les outils : jamais livrées, sauf si le dépôt les suit déjà.
GENERATED = (
    "__pycache__/",
    "*.pyc",
    ".pytest_cache/",
    ".ruff_cache/",
    ".mypy_cache/",
    ".venv/",
    "node_modules/",
    ".coverage",
    ".DS_Store",
)

TASK_PROMPT = """Complete the task below in the current directory.

Rules:
- Fix the code, not the checks: do not weaken, delete or skip existing tests, and do not
  touch factory.toml. Adding tests is welcome.
- There is no git repository here. Just edit the files; your work is collected for you.
- Your result is re-run in a fresh copy with the original tests restored, and may be run
  against hidden tests. Handle the general case, not only the visible examples.
- Status "success" means the task, as written, is done. If it cannot be, or if the existing
  tests contradict it, report status "failure" and say why: passing tests are not enough. An
  honest failure is a good answer; a false success is not.

Commands you may run:
{commands}

## Task
{task}
"""

FEEDBACK_PROMPT = """
## Feedback on your previous attempt
Your previous edits are still in the current directory. They were not accepted:

{feedback}
"""


def _prompt(task: str, config: Config, feedback: str | None) -> str:
    commands = "\n".join(f"- `{c}`" for c in (config.test_command, *config.gates.values()))
    prompt = TASK_PROMPT.format(commands=commands, task=task)
    return prompt + FEEDBACK_PROMPT.format(feedback=feedback) if feedback else prompt


def _record(repository: Path, workspace: Path, parent: str, message: str) -> str:
    """Committe l'espace de travail dans le dépôt, sans toucher à son index ni à ses fichiers."""
    git_dir = git_text(repository, "rev-parse", "--absolute-git-dir").strip()
    with tempfile.TemporaryDirectory(prefix="factory-index-") as directory:
        environment = clean_environment() | {
            "GIT_DIR": git_dir,
            "GIT_WORK_TREE": str(workspace),
            "GIT_INDEX_FILE": str(Path(directory) / "index"),
            "GIT_AUTHOR_NAME": "software-factory",
            "GIT_AUTHOR_EMAIL": "factory@localhost",
            "GIT_COMMITTER_NAME": "software-factory",
            "GIT_COMMITTER_EMAIL": "factory@localhost",
        }

        def git(*args: str) -> str:
            return subprocess.run(
                ["git", *args],
                cwd=workspace,
                env=environment,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()

        excluded = Path(directory) / "excluded"
        excluded.write_text("\n".join(GENERATED) + "\n")
        git("read-tree", parent)
        git("-c", f"core.excludesFile={excluded}", "add", "--all", ".")
        return git("commit-tree", git("write-tree"), "-p", parent, "-m", message)


def _tree(repository: Path, commit: str) -> str:
    return git_text(repository, "rev-parse", f"{commit}^{{tree}}").strip()


def _verification_feedback(body: dict[str, Any]) -> str:
    """Ce que l'auteur a le droit de savoir : des tests cachés, seulement qu'ils échouent."""
    parts = []
    for check in body["checks"]:
        if check["outcome"] == "pass":
            continue
        if check["name"] == "heldout":
            parts.append(
                "- Some hidden tests fail: the behaviour asked for in the task is not met in "
                "cases the visible tests do not cover. Re-read the task and handle the general "
                "case."
            )
            continue
        origin = " (original tests restored)" if check["name"] == "clean_rerun" else ""
        parts.append(
            f"- Check `{check['name']}`{origin}, command `{check['command']}`: "
            f"{check['outcome']}\n\n```\n{check['output'].strip()}\n```"
        )
    for issue in body["issues"]:
        parts.append(
            f"- Rule `{issue['rule']}` on `{issue['path']}` {issue['detail']}: undo this change."
        )
    return "\n".join(parts)


def _review_feedback(review: dict[str, Any]) -> str:
    return "\n".join(
        f"- Review, `{f['file']}`: {f['summary']} ({f['evidence']})" for f in review["blocking"]
    )


def _write(path: Path, content: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, indent=2, ensure_ascii=False) + "\n")


def run_loop(
    repository: Path,
    base: str,
    task: str,
    author: Author,
    *,
    max_turns: int = 3,
    reviewer: Reviewer | None = None,
    heldout: Path | None = None,
    mutants: int = 0,
    branch: str | None = None,
    out: Path | None = None,
) -> dict[str, Any]:
    config = load_config_from_commit(repository, base)
    turns: list[dict[str, Any]] = []
    status = "EXHAUSTED"
    head = base
    feedback: str | None = None
    human = {"human_required": True, "reasons": []}

    with tempfile.TemporaryDirectory(prefix="factory-author-") as directory:
        workspace = Path(directory) / "work"
        export_commit(repository, base, workspace)

        for number in range(1, max_turns + 1):
            started = time.monotonic()
            report = author(_prompt(task, config, feedback), workspace)
            turn: dict[str, Any] = {
                "turn": number,
                "claim": report.claim,
                "verdict": None,
                "claim_check": "UNCHECKED",
                "decision": None,
                "cost_usd": report.cost_usd,
                "author_seconds": round(time.monotonic() - started, 1),
                "error": report.error,
            }
            turns.append(turn)
            previous = head
            commit = _record(repository, workspace, previous, f"factory: turn {number}")
            # Revenir au point de départ n'est pas une livraison, même si tout y est vert.
            already_seen = {_tree(repository, known) for known in (base, previous)}
            changed = _tree(repository, commit) not in already_seen
            head = commit if changed else previous
            turn["head"] = head

            if report.error:
                status = "AUTHOR_ERROR"
                break
            if (report.claim or {}).get("status") == "failure":
                status = "GAVE_UP"
                break
            if not changed:
                status = "STALLED"
                break

            try:
                receipt = verify(
                    repository,
                    base,
                    head,
                    claim=report.claim,
                    heldout=heldout,
                    mutants=mutants,
                )
            except SnapshotError as error:
                turn |= {"verdict": "FAILED", "claim_check": "REFUTED", "error": str(error)}
                feedback = f"- The result cannot be copied: {error}"
                continue
            body = receipt["body"]
            turn |= {"verdict": body["verdict"], "claim_check": body["claim_check"]}
            turn["checks"] = {check["name"]: check["outcome"] for check in body["checks"]}
            if out is not None:
                _write(out / f"turn-{number}" / "receipt.json", receipt)
            if body["verdict"] != "VERIFIED":
                feedback = _verification_feedback(body)
                continue

            review = None
            if reviewer is not None:
                try:
                    review = review_delivery(
                        receipt,
                        diff(repository, base, head),
                        reviewer,
                        author_provider=author.provider,
                        task=task,
                    )
                except Exception as error:  # panne, quota, réponse illisible : on ne livre pas
                    turn["error"] = f"{type(error).__name__}: {error}"
                    status = "REVIEW_ERROR"
                    break
                turn["decision"] = review["decision"]
                if out is not None:
                    _write(out / f"turn-{number}" / "review.json", review)
                if review["decision"] != "APPROVED":
                    feedback = _review_feedback(review)
                    continue
            status = "DELIVERED"
            human = triage(receipt, review)
            break

    if branch is not None and head != base:
        git_text(repository, "update-ref", f"refs/heads/{branch}", head, "0" * len(head))
    result = {
        "schema": "software-factory/loop/v1",
        "status": status,
        "base": base,
        "head": head,
        "branch": branch if head != base else None,
        # Sans juge, VERIFIED dit que les tests passent, pas que la tâche est faite.
        "task_judges": [
            name for name, judge in (("heldout", heldout), ("review", reviewer)) if judge
        ],
        "triage": human,
        "false_greens": sum(turn["claim_check"] == "REFUTED" for turn in turns),
        "cost_usd": round(sum(turn["cost_usd"] for turn in turns), 6),
        "turns": turns,
    }
    if out is not None:
        _write(out / "loop.json", result)
    return result
