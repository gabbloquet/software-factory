import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "archive", Path(__file__).parents[1] / "scripts" / "archive.py"
)
archive = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(archive)


def test_l_enveloppe_du_fournisseur_disparait():
    record = {"pr": "pr-1", "answer": {"decision": "approve"}, "raw": {"session_id": "x"}}
    assert archive.clean(record) == {"pr": "pr-1", "answer": {"decision": "approve"}, "usage": {}}


def test_une_donnee_sensible_est_reperee(monkeypatch):
    monkeypatch.setenv("DEMO_API_KEY", "valeur-secrete")
    assert archive.problems("écrire à quelqu.un@societe.fr")
    assert archive.problems("clé : valeur-secrete") == ["valeur de DEMO_API_KEY"]
    assert archive.problems("/Users/quelquun/projet")
    assert archive.problems("alice@example.org, Tuesday") == []
