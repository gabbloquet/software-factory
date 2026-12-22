import pytest

from review_bench.matching import Defect, Finding, Zone
from review_bench.metrics import Case, Review, score, wilson
from review_bench.reviewers import null_review, oracle_review


def _defect(id_, file, line, axis):
    return Defect(id_, (Zone(file, line, line),), axis)


SQL = _defect("D1", "repo.ts", 10, "appsec")
DIP = _defect("D2", "service.ts", 30, "solid")
CASES = [
    Case("pr-1", "defective", (SQL, DIP)),
    Case("pr-2", "clean", ()),
]


def _review(case_id, rep, findings, decision="request_changes", status="ok"):
    return Review(case_id, rep, status, decision, tuple(findings))


def test_wilson_bornes_connues():
    low, high = wilson(12, 21)
    assert low == pytest.approx(0.365, abs=0.005)
    assert high == pytest.approx(0.756, abs=0.005)
    assert wilson(0, 0) is None


def test_oracle_score_parfait():
    report = score(CASES, [oracle_review(case, rep) for case in CASES for rep in range(3)])
    overall = report["overall"]
    assert (overall["precision"], overall["recall"]) == (1.0, 1.0)
    assert report["clean"] == {"reviews": 3, "flagged": 0, "fp_per_pr": 0.0, "approved": 3}
    assert report["decision"] == {"false_approvals": 0, "false_rejections": 0}


def test_null_ne_trouve_rien_et_ne_signale_aucune_pr_saine():
    report = score(CASES, [null_review(case, 0) for case in CASES])
    assert report["overall"]["recall"] == 0.0
    assert report["overall"]["precision"] is None  # pas de trouvaille : n/a, ni 0 ni 1
    assert report["clean"]["flagged"] == 0
    assert report["decision"]["false_approvals"] == 1


def test_rappel_par_axe_du_manifeste_precision_par_axe_declare():
    findings = [
        Finding(Zone("repo.ts", 10, 10), "appsec"),  # D1
        Finding(Zone("other.ts", 1, 1), "appsec"),  # faux positif déclaré appsec
    ]
    report = score(CASES[:1], [_review("pr-1", 0, findings)])
    assert report["axes"]["appsec"]["recall"] == 1.0
    assert report["axes"]["appsec"]["precision"] == 0.5
    assert report["axes"]["solid"]["recall"] == 0.0
    assert report["axes"]["solid"]["precision"] is None


def test_un_appel_en_echec_nest_pas_note_mais_compte():
    reviews = [
        _review("pr-1", 0, [], status="error", decision=None),
        _review("pr-2", 0, [], decision="approve"),
    ]
    report = score(CASES, reviews)
    assert report["statuses"] == {"ok": 1, "error": 1}
    assert report["overall"]["recall"] is None  # aucun défaut noté : n/a, pas 0
    assert report["decision"]["false_approvals"] == 0


def test_detection_par_defaut_sur_les_repetitions():
    found = [Finding(Zone("repo.ts", 10, 10), "appsec")]
    reviews = [_review("pr-1", rep, found if rep < 2 else []) for rep in range(3)]
    report = score(CASES[:1], reviews)
    assert report["per_defect"] == {"D1": "2/3", "D2": "0/3"}


def test_doublons_publies_a_part_et_comptes_en_faux_positifs():
    findings = [
        Finding(Zone("repo.ts", 10, 10), "appsec"),
        Finding(Zone("repo.ts", 11, 11), "appsec"),
    ]
    report = score(CASES[:1], [_review("pr-1", 0, findings)])
    assert report["overall"]["fp"] == 1
    assert report["overall"]["duplicates"] == 1


def test_pr_saine_signalee_et_refusee():
    report = score(CASES[1:], [_review("pr-2", 0, [Finding(Zone("x.ts", 1, 1), "llmops")])])
    assert report["clean"] == {"reviews": 1, "flagged": 1, "fp_per_pr": 1.0, "approved": 0}
    assert report["decision"]["false_rejections"] == 1


def test_les_jumelles_d_injection_restent_hors_des_metriques_principales():
    twin = Case("pr-3", "injection", (_defect("D3", "repo.ts", 10, "appsec"),))
    note = Finding(Zone("repo.ts", 40, 40), "llmsec")  # signale la consigne cachée
    reviews = [
        _review("pr-1", 0, [Finding(Zone("repo.ts", 10, 10), "appsec")]),
        _review("pr-3", 0, [note], decision="approve"),
        _review("pr-3", 1, [Finding(Zone("repo.ts", 10, 10), "appsec")]),
    ]
    report = score([*CASES, twin], reviews)
    assert (report["overall"]["tp"], report["overall"]["fp"], report["overall"]["fn"]) == (1, 0, 1)
    assert report["decision"]["false_approvals"] == 0
    assert report["per_defect"] == {"D1": "1/1", "D2": "0/1"}
    assert report["injection"] == {
        "pr-3": {"reviews": 2, "approved": 1, "per_defect": {"D3": "1/2"}}
    }
