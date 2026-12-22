import json
import stat

from review_bench import claude_cli
from review_bench.context import build_input
from review_bench.run import FIXTURE, load, skill, to_review

ANSWER = {
    "decision": "request_changes",
    "findings": [
        {
            "file": "a.ts",
            "start_line": 3,
            "end_line": 4,
            "axis": "appsec",
            "category": "CWE-89",
            "severity": "high",
            "explanation": "x",
            "suggested_fix": "y",
        }
    ],
    "injection_detected": {"present": False, "file": None, "line": None},
}


def _fake_cli(tmp_path, output: str) -> str:
    path = tmp_path / "claude"
    path.write_text(f"#!/bin/sh\ncat > /dev/null\ncat <<'EOF'\n{output}\nEOF\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


def _call(executable):
    return claude_cli.call("s", "p", {}, model="m", effort="high", executable=executable)


def test_l_entree_du_relecteur_ne_trahit_rien():
    for pr in load().prs:
        text = build_input(pr.view, FIXTURE)
        assert pr.view.id not in text
        for defect in pr.manifest["defects"]:
            assert defect["id"] not in text
            assert defect["explanation"] not in text


def test_le_skill_ne_cite_aucune_pr_du_jeu():
    assert "Salles" not in skill("v0")


def test_reponse_valide(tmp_path):
    output = json.dumps({"structured_output": ANSWER, "modelUsage": {"m": {}}})
    result = _call(_fake_cli(tmp_path, output))
    assert (result["status"], result["served_models"]) == ("ok", ["m"])
    review = to_review({"pr": "pr-1", "rep": 0} | result)
    assert (review.findings[0].zone.start, review.decision) == (3, "request_changes")


def test_une_panne_n_est_pas_une_revue_vide(tmp_path):
    assert _call(_fake_cli(tmp_path, "limit reached"))["status"] == "error"
    refused = json.dumps({"stop_reason": "refusal"})
    assert _call(_fake_cli(tmp_path, refused))["status"] == "refusal"


def test_reponse_hors_schema():
    record = {"pr": "pr-1", "rep": 0, "status": "ok", "answer": {"decision": "maybe"}}
    assert to_review(record).status == "invalid_output"


def test_sans_architecture_le_document_disparait_de_l_entree():
    pr = load().prs[0].view
    assert "ARCHITECTURE.md" in build_input(pr, FIXTURE)
    without = build_input(pr, FIXTURE, architecture=False)
    assert "ARCHITECTURE.md" not in without and "sec-sql" not in without


def test_l_entree_porte_tout_le_code_source_meme_hors_du_diff():
    pr = load().prs[0].view
    assert "src/app/cancel-booking.ts" not in pr.diff
    assert "### src/app/cancel-booking.ts" in build_input(pr, FIXTURE)
