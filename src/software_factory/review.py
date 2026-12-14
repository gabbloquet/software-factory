"""Revue d'une livraison par un modèle d'un autre fournisseur que l'auteur.

La revue ne coûte rien tant que le reçu n'est pas VERIFIED : le déterministe passe
d'abord. Le relecteur reçoit le diff et les preuves rejouées ; la déclaration de l'agent
lui est montrée comme une affirmation à contester, pas comme une preuve.
"""

import json
from typing import Any, Protocol

DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"

REVIEW_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "severity": {"type": "string", "enum": ["blocking", "minor"]},
                    "file": {"type": "string"},
                    "summary": {"type": "string"},
                    "evidence": {"type": "string"},
                },
                "required": ["severity", "file", "summary", "evidence"],
            },
        }
    },
    "required": ["findings"],
}

PROMPT = """You review a code change written by an AI coding agent from another vendor.
Be adversarial: look for wrong behaviour, special cases that only satisfy the visible tests,
weakened or bypassed tests, missing edge cases, and changes outside the task.

The agent's own claim is included below. A claim is not evidence: judge only the diff and the
check results, which were re-run by an independent verifier in a fresh copy.

Report a finding as "blocking" only if the change should not be merged as is, and quote the
evidence (file and line from the diff). Style preferences are "minor". No findings is a valid
answer.

## Task
{task}

## Independent checks
{checks}

## Agent claim (not evidence)
{claim}

## Diff
{diff}
"""


class Reviewer(Protocol):
    provider: str

    def __call__(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]: ...


class GeminiReviewer:
    provider = "gemini"

    def __init__(self, model: str = DEFAULT_GEMINI_MODEL):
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


def review_delivery(
    receipt: dict[str, Any],
    diff: str,
    reviewer: Reviewer,
    *,
    author_provider: str,
    task: str | None = None,
) -> dict[str, Any]:
    body = receipt["body"]
    result: dict[str, Any] = {
        "receipt_id": receipt["id"],
        "reviewer_provider": reviewer.provider,
        "author_provider": author_provider,
        "warnings": ["same-provider-review"] if reviewer.provider == author_provider else [],
    }
    if body.get("verdict") != "VERIFIED":
        return result | {"decision": "SKIPPED", "blocking": [], "minor": []}

    checks = "\n".join(
        f"- {check['name']}: {check['outcome']} (`{check['command']}`)" for check in body["checks"]
    )
    prompt = PROMPT.format(
        task=task or "(not provided)",
        checks=checks,
        claim=json.dumps(body.get("claim"), ensure_ascii=False),
        diff=diff,
    )
    findings = reviewer(prompt, REVIEW_SCHEMA)["findings"]
    blocking = [f for f in findings if f["severity"] == "blocking"]
    minor = [f for f in findings if f["severity"] != "blocking"]
    decision = "CHANGES_REQUESTED" if blocking else "APPROVED"
    return result | {"decision": decision, "blocking": blocking, "minor": minor}
