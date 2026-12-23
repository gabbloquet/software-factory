import json

import pytest

from review_bench import http_api
from review_bench.compare import difference
from review_bench.http_api import ApiError
from review_bench.matching import Defect, Finding, Zone
from review_bench.metrics import Case, Review

GEMINI = {
    "candidates": [
        {
            "finishReason": "STOP",
            "content": {"parts": [{"text": "je réfléchis", "thought": True}, {"text": '{"a": 1}'}]},
        }
    ],
    "modelVersion": "g",
    "usageMetadata": {
        "promptTokenCount": 1000,
        "candidatesTokenCount": 50,
        "thoughtsTokenCount": 50,
    },
}
MISTRAL = {
    "model": "m",
    "choices": [
        {
            "finish_reason": "stop",
            "message": {
                "content": [
                    {"type": "thinking", "thinking": []},
                    {"type": "text", "text": '{"a": 1}'},
                ]
            },
        }
    ],
    "usage": {"prompt_tokens": 1000, "completion_tokens": 100},
}


@pytest.fixture(autouse=True)
def _keys(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "clé-de-test")
    monkeypatch.setenv("MISTRAL_API_KEY", "clé-de-test")


def _call(provider, *answers):
    queue, waits = list(answers), []

    def send(url, headers, body, timeout):
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    result = http_api.call(
        provider,
        "s",
        "p",
        {},
        model="m",
        effort="high",
        input_usd=1,
        output_usd=10,
        send=send,
        sleep=waits.append,
    )
    return result, waits


@pytest.mark.parametrize(("provider", "raw"), [("gemini", GEMINI), ("mistral", MISTRAL)])
def test_reponse_sans_la_reflexion_et_cout_reflexion_comprise(provider, raw):
    result, _ = _call(provider, raw)
    assert (result["status"], result["answer"]) == ("ok", {"a": 1})
    assert result["cost_usd"] == pytest.approx(0.002)
    assert "clé-de-test" not in json.dumps(result, ensure_ascii=False)


def test_une_panne_passagere_est_reessayee():
    result, waits = _call("mistral", ApiError("429", retryable=True), MISTRAL)
    assert (result["status"], result["attempts"], waits) == ("ok", 2, [5])


def test_une_erreur_definitive_ne_l_est_pas():
    result, waits = _call("mistral", ApiError("400", retryable=False))
    assert (result["status"], waits) == ("error", [])


def test_reponse_tronquee_ou_bloquee():
    cut = {**GEMINI, "candidates": [{"finishReason": "MAX_TOKENS"}]}
    assert _call("gemini", cut)[0]["status"] == "truncated"
    assert _call("gemini", {"promptFeedback": {}})[0]["status"] == "refusal"


def test_ecart_apparie_entre_deux_modeles():
    zone = Zone("a.ts", 1, 1)
    cases = [Case(f"pr-{i}", "defective", (Defect("D", (zone,), "appsec"),)) for i in range(4)]
    sees = [Review(c.id, 0, "ok", "request_changes", (Finding(zone, "appsec"),)) for c in cases]
    blind = [Review(c.id, 0, "ok", "approve", ()) for c in cases]
    gaps = difference(sees, blind, cases, draws=100)
    assert gaps["rappel"] == (1.0, 1.0, 1.0)
    assert gaps["faux positifs par PR"] == (0.0, 0.0, 0.0)
    assert gaps["en trop par PR"] == (0.0, 0.0, 0.0)
