"""Qui écrit, qui relit : l'auteur et le relecteur viennent de deux fournisseurs différents.

Un modèle relit mal ce qu'un modèle de la même famille a écrit : mêmes angles morts, même
indulgence. Le relecteur est donc choisi chez un autre fournisseur que l'auteur, parmi ceux
dont la clé ou le CLI est disponible. Le même fournisseur n'est accepté que sur demande
explicite, et la revue le signale alors (`same-provider-review`), ce qui garde un humain.
"""

import json
import os
import shutil
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from software_factory.execution import clean_environment


class AgentError(Exception):
    pass


@dataclass(frozen=True)
class Author:
    name: str
    provider: str
    label: str
    reviewers: tuple[str, ...]  # relecteurs proposés, dans l'ordre de préférence


@dataclass(frozen=True)
class ReviewerSpec:
    name: str
    provider: str
    label: str
    default_model: str
    keys: tuple[str, ...] = ()  # une seule suffit
    cli: str | None = None

    def missing(self, env: Mapping[str, str], clis: Mapping[str, bool]) -> str | None:
        """Ce qui manque pour l'utiliser, ou None."""
        if self.keys and not any(env.get(key) for key in self.keys):
            return " ou ".join(self.keys)
        if self.cli and not clis.get(self.cli):
            return f"le CLI `{self.cli}`"
        return None


AUTHORS = {
    "claude-code": Author("claude-code", "anthropic", "Claude Code", ("gemini", "openai")),
    "codex": Author("codex", "openai", "Codex", ("claude", "gemini")),
}
REVIEWERS = {
    "gemini": ReviewerSpec(
        "gemini", "google", "Gemini", "gemini-3.8-flash", keys=("GOOGLE_API_KEY", "GEMINI_API_KEY")
    ),
    "claude": ReviewerSpec("claude", "anthropic", "Claude (claude -p)", "opus", cli="claude"),
    "openai": ReviewerSpec(
        "openai", "openai", "OpenAI (ChatGPT)", "gpt-6.2-sol", keys=("OPENAI_API_KEY",)
    ),
}
DEFAULT_AUTHOR = "claude-code"


def _author(name: str) -> Author:
    if name not in AUTHORS:
        raise AgentError(f"auteur inconnu : {name} (connus : {', '.join(AUTHORS)})")
    return AUTHORS[name]


def available_clis() -> dict[str, bool]:
    return {name: shutil.which(name) is not None for name in ("claude", "codex")}


def choose_reviewer(
    author: str,
    requested: str | None,
    *,
    env: Mapping[str, str] | None = None,
    clis: Mapping[str, bool] | None = None,
    allow_same_provider: bool = False,
) -> ReviewerSpec:
    env = os.environ if env is None else env
    clis = available_clis() if clis is None else clis
    writer = _author(author)
    if requested is not None:
        if requested not in REVIEWERS:
            raise AgentError(f"relecteur inconnu : {requested} (connus : {', '.join(REVIEWERS)})")
        spec = REVIEWERS[requested]
        if spec.provider == writer.provider and not allow_same_provider:
            raise AgentError(
                f"{spec.label} et {writer.label} sont du même fournisseur ({spec.provider}) : "
                "choisis un autre relecteur, ou --allow-same-provider"
            )
        if missing := spec.missing(env, clis):
            raise AgentError(f"relecteur {spec.label} : il manque {missing}")
        return spec
    others = [REVIEWERS[name] for name in writer.reviewers]
    for spec in others:
        if spec.missing(env, clis) is None:
            return spec
    needs = "; ".join(f"{spec.label} : {spec.missing(env, clis)}" for spec in others)
    raise AgentError(f"aucun relecteur d'un autre fournisseur que {writer.label} ({needs})")


def load_agents(data: Mapping[str, Any]) -> dict[str, str | None]:
    """La section `[agents]` de factory.toml : qui écrit, et éventuellement qui relit."""
    section = data.get("agents", {})
    if unknown := set(section) - {"author", "reviewer"}:
        raise AgentError(f"factory.toml : clé inconnue dans agents : {', '.join(sorted(unknown))}")
    author = section.get("author", DEFAULT_AUTHOR)
    _author(author)
    reviewer = section.get("reviewer")
    if reviewer is not None and reviewer not in REVIEWERS:
        raise AgentError(f"factory.toml : relecteur inconnu : {reviewer}")
    return {"author": author, "reviewer": reviewer}


class GeminiReviewer:
    provider = "google"

    def __init__(self, model: str = REVIEWERS["gemini"].default_model):
        from google import genai

        self.model = model
        self._client = genai.Client()  # GOOGLE_API_KEY ou GEMINI_API_KEY

    def __call__(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        response = self._client.models.generate_content(
            model=self.model,
            contents=prompt,
            config={"response_mime_type": "application/json", "response_json_schema": schema},
        )
        return json.loads(response.text)


def _strict(schema: Any) -> Any:
    """Le mode strict d'OpenAI veut tous les champs requis et aucun champ en plus."""
    if isinstance(schema, dict):
        strict = {key: _strict(value) for key, value in schema.items()}
        if strict.get("type") == "object":
            strict["additionalProperties"] = False
            strict["required"] = list(strict.get("properties", {}))
        return strict
    if isinstance(schema, list):
        return [_strict(item) for item in schema]
    return schema


class OpenAIReviewer:
    provider = "openai"

    def __init__(self, model: str = REVIEWERS["openai"].default_model):
        from openai import OpenAI

        self.model = model
        self._client = OpenAI()  # OPENAI_API_KEY

    def __call__(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        response = self._client.responses.create(
            model=self.model,
            input=prompt,
            text={
                "format": {
                    "type": "json_schema",
                    "name": "review",
                    "schema": _strict(schema),
                    "strict": True,
                }
            },
        )
        return json.loads(response.output_text)


class ClaudeReviewer:
    """Claude sans outils, par `claude -p` : sur l'abonnement, sans clé d'API."""

    provider = "anthropic"

    def __init__(
        self,
        model: str = REVIEWERS["claude"].default_model,
        executable: str = "claude",
        timeout_seconds: int = 600,
    ):
        self.model = model
        self.executable = executable
        self.timeout_seconds = timeout_seconds

    def __call__(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        environment = clean_environment()
        environment.pop("CLAUDECODE", None)
        completed = subprocess.run(
            [
                self.executable,
                "-p",
                "--output-format=json",
                f"--json-schema={json.dumps(schema)}",
                f"--model={self.model}",
                "--tools=",
                "--setting-sources=",
                "--strict-mcp-config",
                "--no-session-persistence",
            ],
            input=prompt,
            env=environment,
            capture_output=True,
            text=True,
            timeout=self.timeout_seconds,
        )
        try:
            answer = json.loads(completed.stdout)
        except json.JSONDecodeError as error:
            detail = (completed.stderr or completed.stdout)[-300:]
            raise AgentError(f"claude -p : {detail}") from error
        if answer.get("is_error") or answer.get("structured_output") is None:
            raise AgentError(f"claude -p : {answer.get('result') or answer.get('subtype')}")
        return answer["structured_output"]


MAKERS: dict[str, Callable[[str], Any]] = {
    "gemini": GeminiReviewer,
    "openai": OpenAIReviewer,
    "claude": ClaudeReviewer,
}


def make_reviewer(spec: ReviewerSpec, model: str | None = None) -> Any:
    return MAKERS[spec.name](model or spec.default_model)
