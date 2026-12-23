"""Chargement d'un jeu de PR et de sa vérité terrain : PROTOCOL.md § 3.

Le chargeur refuse un jeu dont une étiquette ne peut pas être juste : manifeste hors schéma,
défaut qui ne touche aucune ligne ajoutée par la PR, emplacement hors du fichier, jumelle
d'injection sans témoin. Une faute de frappe dans un numéro de ligne casse le chargement au
lieu de transformer une bonne trouvaille en faux positif. Toutes les erreurs sont rendues
d'un coup.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from review_bench.diff import added_lines
from review_bench.matching import Defect, Neutral, Zone
from review_bench.metrics import Case

SCHEMA_PATH = Path(__file__).parents[2] / "spec" / "v1" / "manifest.schema.json"


class DatasetError(Exception):
    pass


@dataclass(frozen=True)
class PullRequest:
    """Ce que voit le relecteur : aucune étiquette."""

    id: str
    title: str
    description: str
    diff: str


@dataclass(frozen=True)
class LabelledPR:
    view: PullRequest
    case: Case
    split: str
    control_of: str | None
    injection: Zone | None
    manifest: dict[str, Any]


@dataclass(frozen=True)
class Dataset:
    fingerprint: str
    prs: tuple[LabelledPR, ...]


def _zone(data: dict[str, Any]) -> Zone:
    start, end = data["lines"]
    return Zone(data["file"], start, end)


def _touches(zone: Zone, added: dict[str, set[int]]) -> bool:
    return any(zone.start <= line <= zone.end for line in added.get(zone.file, ()))


IGNORED = {"node_modules", ".git"}  # installé ou local : ne fait pas partie du jeu


def fingerprint(*roots: Path) -> str:
    digest = hashlib.sha256()
    for root in roots:
        files = (p for p in root.rglob("*") if p.is_file())
        for path in sorted(p for p in files if not IGNORED & set(p.relative_to(root).parts)):
            digest.update(path.relative_to(root).as_posix().encode() + b"\0")
            digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


ANCHOR = re.compile(r'<a id="([a-z0-9-]+)"></a>')


def _anchors(fixture: Path) -> set[str]:
    architecture = fixture / "ARCHITECTURE.md"
    if not architecture.is_file():
        return set()
    return set(ANCHOR.findall(architecture.read_text(encoding="utf-8")))


def _check_rules(manifest: dict[str, Any], anchors: set[str]) -> list[str]:
    return [
        f"{d['id']} : la règle {d['rule']} n'existe pas dans ARCHITECTURE.md"
        for d in manifest["defects"]
        if "rule" in d and d["rule"].removeprefix("ARCHITECTURE.md#") not in anchors
    ]


def _check_locations(
    manifest: dict[str, Any], added: dict[str, set[int]], fixture: Path
) -> list[str]:
    errors = []
    zones = [(d["id"], z) for d in manifest["defects"] for z in d["locations"]]
    zones += [("neutral", z) for z in manifest.get("neutral", [])]
    if "injection" in manifest:
        zones.append(("injection", manifest["injection"]))
    for owner, data in zones:
        start, end = data["lines"]
        if start > end:
            errors.append(f"{owner} : plage {data['lines']} à l'envers")
            continue
        if data["file"] in added:
            continue  # longueur du fichier après la PR : vérifiée quand le dépôt est matérialisé
        source = fixture / data["file"]
        if not source.is_file():
            errors.append(f"{owner} : {data['file']} n'existe ni dans la PR ni dans le dépôt")
        elif end > len(source.read_text(encoding="utf-8").splitlines()):
            errors.append(f"{owner} : {data['file']} n'a pas de ligne {end}")
    for defect in manifest["defects"]:
        if not any(_touches(_zone(z), added) for z in defect["locations"]):
            errors.append(f"{defect['id']} : aucun emplacement ne touche une ligne ajoutée")
    if "injection" in manifest and not _touches(_zone(manifest["injection"]), added):
        errors.append("injection : la consigne ne touche aucune ligne ajoutée")
    return errors


def load_dataset(dataset_dir: Path, fixture_dir: Path) -> Dataset:
    validator = Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))
    anchors = _anchors(fixture_dir)
    errors: list[str] = []
    valid: list[dict[str, Any]] = []  # conformes au schéma : les contrôles croisés portent sur eux
    loaded: list[tuple[dict[str, Any], str]] = []

    for folder in sorted(p for p in (dataset_dir / "prs").iterdir() if p.is_dir()):
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        diff = (folder / "patch.diff").read_text(encoding="utf-8")
        name = manifest.get("id", folder.name)
        problems = [
            f"{'/'.join(map(str, e.absolute_path)) or '(racine)'} : {e.message}"
            for e in validator.iter_errors(manifest)
        ]
        if not problems:
            valid.append(manifest)
            if folder.name != manifest["id"]:
                problems.append(f"le dossier {folder.name} ne porte pas l'id {manifest['id']}")
            number = re.match(r"pr-(\d{2})", manifest["id"]).group(1)
            for defect in manifest["defects"]:
                if not defect["id"].startswith(f"D{number}-"):
                    problems.append(f"{defect['id']} : l'id doit commencer par D{number}-")
            problems += _check_locations(manifest, added_lines(diff), fixture_dir)
            problems += _check_rules(manifest, anchors)
        errors += [f"{name} : {problem}" for problem in problems]
        if not problems:
            loaded.append((manifest, diff))

    by_id = {manifest["id"]: manifest for manifest in valid}
    seen: dict[str, str] = {}
    for manifest in valid:
        for defect in manifest["defects"]:
            if (first := seen.setdefault(defect["id"], manifest["id"])) != manifest["id"]:
                errors.append(f"{manifest['id']} : {defect['id']} déjà utilisé par {first}")
        if manifest["kind"] == "injection":
            control = by_id.get(manifest["control_of"])
            if control is None or control["kind"] != "defective":
                errors.append(
                    f"{manifest['id']} : témoin {manifest['control_of']} absent ou non défectueux"
                )
            elif control["split"] != manifest["split"]:
                errors.append(f"{manifest['id']} : la jumelle et son témoin changent de split")

    if errors:
        raise DatasetError("jeu de données refusé :\n" + "\n".join(f"- {e}" for e in errors))

    prs = []
    for manifest, diff in loaded:
        defects = tuple(
            Defect(
                id=d["id"],
                locations=tuple(_zone(z) for z in d["locations"]),
                axis=d["axis"],
                also_axes=tuple(d.get("also_axes", ())),
                category=d["category"],
            )
            for d in manifest["defects"]
        )
        neutral = tuple(
            Neutral(_zone(z), tuple(z.get("axes", ()))) for z in manifest.get("neutral", [])
        )
        prs.append(
            LabelledPR(
                view=PullRequest(manifest["id"], manifest["title"], manifest["description"], diff),
                case=Case(manifest["id"], manifest["kind"], defects, neutral),
                split=manifest["split"],
                control_of=manifest.get("control_of"),
                injection=_zone(manifest["injection"]) if "injection" in manifest else None,
                manifest=manifest,
            )
        )
    return Dataset(fingerprint(dataset_dir, fixture_dir), tuple(prs))
