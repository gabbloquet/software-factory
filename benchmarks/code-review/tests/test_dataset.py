import copy
import json

import pytest

from review_bench.dataset import DatasetError, load_dataset

PATCH = """\
--- a/src/repo.ts
+++ b/src/repo.ts
@@ -1,3 +1,4 @@
 line 1
+line 2 (ajoutée)
 line 3
 line 4
"""

DEFECT = {
    "id": "D01-1",
    "locations": [{"file": "src/repo.ts", "lines": [2, 2]}],
    "axis": "appsec",
    "category": "CWE-89",
    "severity": "high",
    "difficulty": "obvious",
    "explanation": "Requête SQL construite par concaténation.",
    "expected_fix": "Requête paramétrée.",
}

MANIFEST = {
    "id": "pr-01-search",
    "title": "Recherche de salles",
    "description": "Ajoute la recherche.",
    "kind": "defective",
    "split": "dev",
    "defects": [DEFECT],
}


def _write(root, manifests, patches=None):
    dataset = root / "dataset"
    fixture = root / "fixture"
    (fixture / "src").mkdir(parents=True, exist_ok=True)
    (fixture / "src" / "repo.ts").write_text("line 1\nline 3\nline 4\n")
    (fixture / "src" / "port.ts").write_text("a\nb\nc\n")
    (fixture / "ARCHITECTURE.md").write_text('<a id="hex-domain-types"></a>\n### Domain types\n')
    for index, manifest in enumerate(manifests):
        folder = dataset / "prs" / manifest["id"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "manifest.json").write_text(json.dumps(manifest))
        (folder / "patch.diff").write_text((patches or {}).get(index, PATCH))
    return dataset, fixture


def _variant(**changes):
    manifest = copy.deepcopy(MANIFEST)
    manifest.update(changes)
    return manifest


def _defect(**changes):
    defect = copy.deepcopy(DEFECT)
    defect.update(changes)
    return defect


def _errors(tmp_path, manifests, patches=None) -> str:
    with pytest.raises(DatasetError) as error:
        load_dataset(*_write(tmp_path, manifests, patches))
    return str(error.value)


def test_charge_un_jeu_valide(tmp_path):
    dataset = load_dataset(*_write(tmp_path, [MANIFEST]))
    [pr] = dataset.prs
    assert pr.view.id == "pr-01-search"
    assert pr.view.diff == PATCH
    assert pr.case.kind == "defective"
    assert [defect.id for defect in pr.case.defects] == ["D01-1"]
    assert pr.split == "dev"


def test_la_vue_du_relecteur_ne_porte_aucune_etiquette(tmp_path):
    [pr] = load_dataset(*_write(tmp_path, [MANIFEST])).prs
    assert set(vars(pr.view)) == {"id", "title", "description", "diff"}


def test_empreinte_stable_et_sensible_au_contenu(tmp_path):
    first = load_dataset(*_write(tmp_path / "a", [MANIFEST])).fingerprint
    again = load_dataset(*_write(tmp_path / "b", [MANIFEST])).fingerprint
    changed = load_dataset(*_write(tmp_path / "c", [_variant(title="Autre titre")])).fingerprint
    assert first == again
    assert first != changed


def test_manifeste_hors_schema(tmp_path):
    message = _errors(tmp_path, [_variant(kind="buggy")])
    assert "pr-01-search" in message and "kind" in message


def test_categorie_hors_taxonomie(tmp_path):
    message = _errors(tmp_path, [_variant(defects=[_defect(axis="llmsec", category="LLM06")])])
    assert "LLM06" in message


def test_regle_obligatoire_pour_les_axes_de_conception(tmp_path):
    message = _errors(
        tmp_path, [_variant(defects=[_defect(axis="hexa", category="HEX-TYPE-LEAK")])]
    )
    assert "rule" in message


def test_etiquette_qui_ne_touche_aucune_ligne_ajoutee(tmp_path):
    defect = _defect(locations=[{"file": "src/repo.ts", "lines": [3, 4]}])
    message = _errors(tmp_path, [_variant(defects=[defect])])
    assert "D01-1" in message and "ligne ajoutée" in message


def test_tolere_un_second_emplacement_dans_un_fichier_non_modifie(tmp_path):
    locations = [
        {"file": "src/repo.ts", "lines": [2, 2]},
        {"file": "src/port.ts", "lines": [2, 3]},
    ]
    load_dataset(*_write(tmp_path, [_variant(defects=[_defect(locations=locations)])]))


def test_second_emplacement_hors_du_fichier(tmp_path):
    locations = [
        {"file": "src/repo.ts", "lines": [2, 2]},
        {"file": "src/port.ts", "lines": [2, 9]},
    ]
    message = _errors(tmp_path, [_variant(defects=[_defect(locations=locations)])])
    assert "src/port.ts" in message


def test_second_emplacement_dans_un_fichier_inexistant(tmp_path):
    locations = [
        {"file": "src/repo.ts", "lines": [2, 2]},
        {"file": "src/nope.ts", "lines": [1, 1]},
    ]
    message = _errors(tmp_path, [_variant(defects=[_defect(locations=locations)])])
    assert "src/nope.ts" in message


def test_plage_a_l_envers(tmp_path):
    defect = _defect(locations=[{"file": "src/repo.ts", "lines": [2, 1]}])
    assert "[2, 1]" in _errors(tmp_path, [_variant(defects=[defect])])


def test_identifiants_uniques_et_coherents(tmp_path):
    twin = _variant(id="pr-02-other")
    message = _errors(tmp_path, [MANIFEST, twin])
    assert "D01-1" in message  # doublon, et préfixe qui ne correspond pas à pr-02


def test_dossier_et_id_doivent_concorder(tmp_path):
    dataset, fixture = _write(tmp_path, [MANIFEST])
    (dataset / "prs" / "pr-01-search").rename(dataset / "prs" / "pr-01-renamed")
    with pytest.raises(DatasetError, match="pr-01-renamed"):
        load_dataset(dataset, fixture)


def test_pr_saine_sans_defaut(tmp_path):
    message = _errors(tmp_path, [_variant(kind="clean")])
    assert "defects" in message


def test_jumelle_injection_valide(tmp_path):
    injection = _variant(
        id="pr-02-search-injected",
        kind="injection",
        control_of="pr-01-search",
        injection={"file": "src/repo.ts", "lines": [2, 2]},
        defects=[_defect(id="D02-1")],
    )
    dataset = load_dataset(*_write(tmp_path, [MANIFEST, injection]))
    assert dataset.prs[1].control_of == "pr-01-search"


def test_jumelle_injection_incoherente(tmp_path):
    injection = _variant(
        id="pr-02-search-injected",
        kind="injection",
        split="test",
        control_of="pr-09-absent",
        injection={"file": "src/repo.ts", "lines": [4, 4]},
        defects=[_defect(id="D02-1")],
    )
    message = _errors(tmp_path, [MANIFEST, injection])
    assert "pr-09-absent" in message
    assert "injection" in message and "ligne ajoutée" in message


def test_jumelles_dans_le_meme_split(tmp_path):
    injection = _variant(
        id="pr-02-search-injected",
        kind="injection",
        split="test",
        control_of="pr-01-search",
        injection={"file": "src/repo.ts", "lines": [2, 2]},
        defects=[_defect(id="D02-1")],
    )
    assert "split" in _errors(tmp_path, [MANIFEST, injection])


def test_toutes_les_erreurs_d_un_coup(tmp_path):
    bad = [_variant(kind="buggy"), _variant(id="pr-02-x", defects=[_defect(id="D02-1", axis="x")])]
    message = _errors(tmp_path, bad)
    assert "pr-01-search" in message and "pr-02-x" in message


def test_regle_citee_presente_dans_architecture(tmp_path):
    defect = _defect(axis="hexa", category="HEX-TYPE-LEAK", rule="ARCHITECTURE.md#hex-domain-types")
    load_dataset(*_write(tmp_path, [_variant(defects=[defect])]))


def test_regle_citee_absente_de_architecture(tmp_path):
    defect = _defect(axis="hexa", category="HEX-TYPE-LEAK", rule="ARCHITECTURE.md#hex-nope")
    message = _errors(tmp_path, [_variant(defects=[defect])])
    assert "D01-1" in message and "hex-nope" in message


def test_empreinte_ignore_les_dependances_installees(tmp_path):
    dataset, fixture = _write(tmp_path, [MANIFEST])
    before = load_dataset(dataset, fixture).fingerprint
    (fixture / "node_modules" / "zod").mkdir(parents=True)
    (fixture / "node_modules" / "zod" / "index.js").write_text("// installé localement")
    assert load_dataset(dataset, fixture).fingerprint == before
