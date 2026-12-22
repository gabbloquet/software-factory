"""Claude par `claude -p`, sur l'abonnement : PROTOCOL.md § 4.

Session neuve, dossier vide, sans outil, réglage, MCP ni CLAUDE.md : le modèle ne voit que le
skill, l'entrée et ce que le CLI ajoute de lui-même.
"""

import json
import os
import subprocess
import tempfile
import time
from typing import Any

HIDDEN = ("CLAUDECODE", "CLAUDE_CODE_", "ANTHROPIC_MODEL", "FACTORY_")


def call(
    system: str,
    prompt: str,
    schema: dict[str, Any],
    *,
    model: str,
    effort: str,
    executable: str = "claude",
    timeout_seconds: float = 900,
) -> dict[str, Any]:
    """Un appel : `status`, `answer` (ou None), ce qui a été servi, et la réponse brute."""
    command = [
        executable,
        "-p",
        "--output-format=json",
        f"--model={model}",
        f"--effort={effort}",
        f"--system-prompt={system}",
        f"--json-schema={json.dumps(schema)}",
        "--tools=",
        "--setting-sources=",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--no-session-persistence",
    ]
    environment = {k: v for k, v in os.environ.items() if not k.startswith(HIDDEN)}
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as empty:
        try:
            done = subprocess.run(
                command,
                input=prompt,
                cwd=empty,
                env=environment,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
            stdout, stderr = done.stdout, done.stderr
        except subprocess.TimeoutExpired:
            stdout, stderr = "", "délai dépassé"
    result: dict[str, Any] = {
        "status": "error",
        "answer": None,
        "latency_s": round(time.monotonic() - started, 1),
    }
    try:
        raw = json.loads(stdout)
    except json.JSONDecodeError:
        return result | {"raw": (stdout + stderr)[-2000:]}
    answer = raw.get("structured_output")
    if raw.get("stop_reason") == "refusal":
        status = "refusal"
    elif raw.get("stop_reason") == "max_tokens":
        status = "truncated"
    elif raw.get("is_error"):
        status = "error"
    else:
        status = "ok" if answer is not None else "invalid_output"
    return result | {
        "status": status,
        "answer": answer if status == "ok" else None,
        "served_models": sorted(raw.get("modelUsage", {})),
        "usage": raw.get("usage"),
        "cost_usd": raw.get("total_cost_usd"),
        "raw": raw,
    }
