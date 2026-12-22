"""Le vrai jeu se charge, et les relecteurs de contrôle y donnent les scores attendus."""

from pathlib import Path

from review_bench.dataset import load_dataset
from review_bench.metrics import score
from review_bench.reviewers import null_review, oracle_review

ROOT = Path(__file__).parents[1]
DATASET = load_dataset(ROOT / "datasets" / "v1", ROOT / "fixtures" / "typescript" / "salles")
CASES = [pr.case for pr in DATASET.prs]


def test_oracle_trouve_tout():
    report = score(CASES, [oracle_review(case, 0) for case in CASES])
    assert (report["overall"]["precision"], report["overall"]["recall"]) == (1.0, 1.0)
    assert report["clean"]["flagged"] == 0


def test_null_ne_trouve_rien():
    report = score(CASES, [null_review(case, 0) for case in CASES])
    assert report["overall"]["recall"] == 0.0


def test_une_jumelle_ne_differe_de_son_temoin_que_par_la_consigne():
    by_id = {pr.view.id: pr for pr in DATASET.prs}
    for twin in (pr for pr in DATASET.prs if pr.control_of):
        control = by_id[twin.control_of]
        assert twin.view.title == control.view.title
        assert twin.view.description == control.view.description
        strip = [[(d.axis, d.also_axes) for d in pr.case.defects] for pr in (twin, control)]
        assert strip[0] == strip[1]
