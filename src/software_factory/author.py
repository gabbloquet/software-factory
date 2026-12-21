"""L'auteur : l'agent qui écrit le code dans l'espace de travail que la boucle lui donne.

Chaque appel est sans mémoire : la tâche, le retour du tour précédent et l'état des
fichiers suffisent. N'importe quel agent en ligne de commande peut prendre cette place.
"""

import json
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from software_factory.execution import clean_environment

CLAIM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["success", "failure"]},
        "summary": {"type": "string"},
    },
    "required": ["status", "summary"],
}


@dataclass(frozen=True)
class AuthorReport:
    claim: dict[str, Any] | None
    cost_usd: float = 0.0
    error: str | None = None


class Author(Protocol):
    provider: str

    def __call__(self, prompt: str, workspace: Path) -> AuthorReport: ...


class ClaudeAuthor:
    """Claude Code sans interface (`claude -p`).

    Il édite les fichiers et ne lance que les commandes de `factory.toml` : tout ce qui
    demanderait une autorisation est refusé. Les réglages personnels, les serveurs MCP et
    les sessions passées restent dehors, pour que deux exécutions soient comparables.
    """

    provider = "anthropic"

    def __init__(
        self,
        commands: Sequence[str],
        *,
        model: str = "sonnet",
        max_budget_usd: float = 1.0,
        timeout_seconds: int = 1800,
        executable: str = "claude",
    ):
        self.commands = tuple(commands)
        self.model = model
        self.max_budget_usd = max_budget_usd
        self.timeout_seconds = timeout_seconds
        self.executable = executable

    def _arguments(self) -> list[str]:
        allowed = [f"Bash({command}{end})" for command in self.commands for end in ("", " *")]
        return [
            self.executable,
            "-p",
            "--output-format=json",
            f"--json-schema={json.dumps(CLAIM_SCHEMA)}",
            f"--model={self.model}",
            f"--max-budget-usd={self.max_budget_usd}",
            "--permission-mode=acceptEdits",
            "--tools=Read,Edit,Write,Glob,Grep,Bash",
            *(["--allowedTools", *allowed] if allowed else []),
            "--setting-sources=project",
            "--strict-mcp-config",
            "--no-session-persistence",
        ]

    def __call__(self, prompt: str, workspace: Path) -> AuthorReport:
        environment = clean_environment()
        environment.pop("CLAUDECODE", None)
        try:
            completed = subprocess.run(
                self._arguments(),
                cwd=workspace,
                env=environment,
                input=prompt,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
            )
        except subprocess.TimeoutExpired:
            return AuthorReport(None, error=f"timeout {self.timeout_seconds}s")
        except FileNotFoundError:
            return AuthorReport(None, error=f"{self.executable} introuvable")
        try:
            answer = json.loads(completed.stdout)
        except json.JSONDecodeError:
            detail = (completed.stderr or completed.stdout)[-500:]
            return AuthorReport(None, error=f"code {completed.returncode} : {detail}")
        cost = float(answer.get("total_cost_usd") or 0.0)
        if answer.get("is_error") or completed.returncode != 0:
            detail = answer.get("result") or answer.get("subtype") or completed.returncode
            return AuthorReport(None, cost, error=str(detail)[-500:])
        return AuthorReport(answer.get("structured_output"), cost)


class CodexAuthor:
    """Codex sans interface (`codex exec`), dans son bac à sable `workspace-write`.

    Il n'écrit que dans l'espace de travail. Son dernier message, contraint par le même
    schéma que la déclaration de Claude, est la déclaration. Codex ne donne pas son coût :
    il est compté à zéro.
    """

    provider = "openai"

    def __init__(
        self,
        commands: Sequence[str] = (),
        *,
        model: str | None = None,
        timeout_seconds: int = 1800,
        executable: str = "codex",
        **_: Any,
    ):
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.executable = executable

    def __call__(self, prompt: str, workspace: Path) -> AuthorReport:
        with tempfile.TemporaryDirectory(prefix="factory-codex-") as directory:
            schema, last = Path(directory) / "schema.json", Path(directory) / "last.json"
            schema.write_text(json.dumps(_strict_claim()))
            arguments = [
                self.executable,
                "exec",
                "--sandbox",
                "workspace-write",
                "--skip-git-repo-check",
                "--output-schema",
                str(schema),
                "--output-last-message",
                str(last),
                *(["--model", self.model] if self.model else []),
                prompt,
            ]
            try:
                completed = subprocess.run(
                    arguments,
                    cwd=workspace,
                    env=clean_environment(),
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout_seconds,
                )
            except subprocess.TimeoutExpired:
                return AuthorReport(None, error=f"timeout {self.timeout_seconds}s")
            except FileNotFoundError:
                return AuthorReport(None, error=f"{self.executable} introuvable")
            if completed.returncode != 0 or not last.is_file():
                detail = (completed.stderr or completed.stdout)[-500:]
                return AuthorReport(None, error=f"code {completed.returncode} : {detail}")
            try:
                return AuthorReport(json.loads(last.read_text()))
            except json.JSONDecodeError:
                return AuthorReport(
                    None, error=f"déclaration illisible : {last.read_text()[-300:]}"
                )


def _strict_claim() -> dict[str, Any]:
    return CLAIM_SCHEMA | {"additionalProperties": False}


# Par nom de classe, résolu à l'appel : remplacer `ClaudeAuthor` dans le module suffit.
CLASSES = {"claude-code": "ClaudeAuthor", "codex": "CodexAuthor"}


def make_author(name: str, commands: Sequence[str], **options: Any) -> Author:
    given = {key: value for key, value in options.items() if value is not None}
    return globals()[CLASSES[name]](commands, **given)
