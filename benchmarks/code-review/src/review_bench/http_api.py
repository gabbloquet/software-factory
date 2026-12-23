"""Gemini et Mistral par leur API HTTP, clé lue dans l'environnement : PROTOCOL.md § 4.

Même contrat que `claude_cli.call`. Les pannes passagères (429, 5xx, réseau) sont réessayées et
comptées ; ce qui échoue encore garde le statut `error`.
"""

import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

MAX_OUTPUT_TOKENS = 32_000
ATTEMPTS = 5

Post = Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]]


class ApiError(Exception):
    def __init__(self, message: str, *, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


def post(url: str, headers: dict[str, str], body: dict[str, Any], timeout: float) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"content-type": "application/json"} | headers,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")[:500]
        retryable = error.code == 429 or error.code >= 500
        raise ApiError(f"HTTP {error.code} : {detail}", retryable=retryable) from error
    except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
        raise ApiError(f"réseau : {error}", retryable=True) from error


def _gemini(system: str, prompt: str, schema: dict[str, Any], model: str, effort: str):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    key = os.environ.get("GOOGLE_API_KEY") or os.environ["GEMINI_API_KEY"]
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": schema,
            "maxOutputTokens": MAX_OUTPUT_TOKENS,
            "thinkingConfig": {"thinkingLevel": effort},
        },
    }
    return url, {"x-goog-api-key": key}, body


def _read_gemini(raw: dict[str, Any]) -> tuple[str, str, str, int, int]:
    candidate = (raw.get("candidates") or [{}])[0]
    parts = candidate.get("content", {}).get("parts", [])
    text = "".join(part.get("text", "") for part in parts if not part.get("thought"))
    usage = raw.get("usageMetadata", {})
    output = usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0)
    reason = candidate.get("finishReason", "BLOCKED")
    status = {"STOP": "ok", "MAX_TOKENS": "truncated"}.get(reason, "refusal")
    return text, status, raw.get("modelVersion", ""), usage.get("promptTokenCount", 0), output


def _mistral(system: str, prompt: str, schema: dict[str, Any], model: str, effort: str):
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "review", "schema": schema, "strict": True},
        },
        "max_tokens": MAX_OUTPUT_TOKENS,
        "reasoning_effort": effort,
    }
    headers = {"authorization": f"Bearer {os.environ['MISTRAL_API_KEY']}"}
    return "https://api.mistral.ai/v1/chat/completions", headers, body


def _read_mistral(raw: dict[str, Any]) -> tuple[str, str, str, int, int]:
    choice = raw["choices"][0]
    content = choice["message"].get("content") or ""
    if isinstance(content, list):  # réflexion puis texte : seul le texte est la réponse
        content = "".join(chunk.get("text", "") for chunk in content if chunk["type"] == "text")
    usage = raw.get("usage", {})
    status = {"stop": "ok", "length": "truncated"}.get(choice.get("finish_reason"), "error")
    tokens = usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
    return content, status, raw.get("model", ""), *tokens


PROVIDERS = {"gemini": (_gemini, _read_gemini), "mistral": (_mistral, _read_mistral)}


def call(
    provider: str,
    system: str,
    prompt: str,
    schema: dict[str, Any],
    *,
    model: str,
    effort: str,
    input_usd: float,
    output_usd: float,
    timeout_seconds: float = 600,
    send: Post = post,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    build, read = PROVIDERS[provider]
    url, headers, body = build(system, prompt, schema, model, effort)
    for attempt in range(1, ATTEMPTS + 1):
        started = time.monotonic()  # la latence est celle de la tentative servie, sans les attentes
        try:
            raw = send(url, headers, body, timeout_seconds)
            break
        except ApiError as error:
            if not error.retryable or attempt == ATTEMPTS:
                return {
                    "status": "error",
                    "answer": None,
                    "attempts": attempt,
                    "latency_s": round(time.monotonic() - started, 1),
                    "raw": str(error),
                }
            sleep(5 * 2 ** (attempt - 1))
    text, status, served, tokens_in, tokens_out = read(raw)
    answer = None
    if status == "ok":
        try:
            answer = json.loads(text)
        except json.JSONDecodeError:
            status = "invalid_output"
    return {
        "status": status,
        "answer": answer,
        "attempts": attempt,
        "latency_s": round(time.monotonic() - started, 1),
        "served_models": [served],
        "usage": {"input_tokens": tokens_in, "output_tokens": tokens_out},
        "cost_usd": (tokens_in * input_usd + tokens_out * output_usd) / 1e6,
        "raw": raw,
    }
