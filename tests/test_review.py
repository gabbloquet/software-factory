from software_factory.review import REVIEW_SCHEMA, review_delivery

VERIFIED_RECEIPT = {
    "id": "sha256:x",
    "body": {
        "verdict": "VERIFIED",
        "checks": [{"name": "clean_rerun", "command": "pytest", "outcome": "pass"}],
        "issues": [],
        "claim": {"status": "success", "summary": "everything works, trust me"},
    },
}
DIFF = "--- a/calc.py\n+++ b/calc.py\n-    return a - b\n+    return a + b\n"


class FakeReviewer:
    provider = "gemini"

    def __init__(self, answer):
        self.answer = answer
        self.prompts = []

    def __call__(self, prompt, schema):
        self.prompts.append((prompt, schema))
        return self.answer


def test_no_review_is_spent_on_a_delivery_that_failed_its_checks():
    reviewer = FakeReviewer({"findings": []})
    receipt = {"id": "sha256:x", "body": {**VERIFIED_RECEIPT["body"], "verdict": "FAILED"}}

    result = review_delivery(receipt, DIFF, reviewer, author_provider="anthropic")

    assert result["decision"] == "SKIPPED"
    assert reviewer.prompts == []


def test_the_reviewer_gets_the_diff_and_the_evidence_and_is_told_the_claim_is_not_evidence():
    reviewer = FakeReviewer({"findings": []})

    review_delivery(VERIFIED_RECEIPT, DIFF, reviewer, author_provider="anthropic", task="Fix add")

    prompt, schema = reviewer.prompts[0]
    assert DIFF in prompt
    assert "clean_rerun" in prompt and "Fix add" in prompt
    assert "not evidence" in prompt
    assert schema == REVIEW_SCHEMA


def test_a_blocking_finding_requests_changes():
    finding = {"severity": "blocking", "file": "calc.py", "summary": "overflow", "evidence": "l.2"}
    reviewer = FakeReviewer({"findings": [finding, {**finding, "severity": "minor"}]})

    result = review_delivery(VERIFIED_RECEIPT, DIFF, reviewer, author_provider="anthropic")

    assert result["decision"] == "CHANGES_REQUESTED"
    assert result["blocking"] == [finding]
    assert result["receipt_id"] == "sha256:x"
    assert result["reviewer_provider"] == "gemini"


def test_only_minor_findings_approve():
    minor = {"severity": "minor", "file": "calc.py", "summary": "naming", "evidence": ""}
    reviewer = FakeReviewer({"findings": [minor]})

    result = review_delivery(VERIFIED_RECEIPT, DIFF, reviewer, author_provider="anthropic")

    assert result["decision"] == "APPROVED"
    assert result["minor"] == [minor]


def test_a_review_by_the_author_provider_is_flagged():
    reviewer = FakeReviewer({"findings": []})

    result = review_delivery(VERIFIED_RECEIPT, DIFF, reviewer, author_provider="gemini")

    assert result["decision"] == "APPROVED"
    assert result["warnings"] == ["same-provider-review"]
