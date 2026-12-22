"""Vérifie que chaque PR du jeu s'applique au code de départ, compile et passe ses tests.

Un relecteur ne doit pas trouver un défaut parce que la CI est rouge. Vérifie aussi, sur le code
matérialisé, que chaque emplacement étiqueté tient dans son fichier.

    uv run python scripts/check_prs.py            # tout le jeu
    uv run python scripts/check_prs.py pr-02      # les PR dont l'id commence par pr-02
"""

import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from review_bench.dataset import LabelledPR, load_dataset

ROOT = Path(__file__).parents[1]
FIXTURE = ROOT / "fixtures" / "typescript" / "salles"
STEPS = (["npx", "tsc", "--noEmit"], ["npx", "vitest", "run"])


def check(pr: LabelledPR) -> str | None:
    """Ce qui ne va pas, ou None."""
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder) / "salles"
        shutil.copytree(FIXTURE, work, ignore=shutil.ignore_patterns("node_modules"))
        applied = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", "-"],
            cwd=work,
            input=pr.view.diff,
            capture_output=True,
            text=True,
        )
        if applied.returncode:
            return f"le patch ne s'applique pas : {applied.stderr.strip()}"
        zones = [zone for defect in pr.case.defects for zone in defect.locations]
        zones += [*(n.zone for n in pr.case.neutral), *([pr.injection] if pr.injection else [])]
        for zone in zones:
            path = work / zone.file
            if not path.is_file() or zone.end > len(path.read_text("utf-8").splitlines()):
                return f"{zone.file}:{zone.end} n'existe pas après la PR"
        (work / "node_modules").symlink_to(FIXTURE / "node_modules")
        for step in STEPS:
            done = subprocess.run(step, cwd=work, capture_output=True, text=True)
            if done.returncode:
                return f"{' '.join(step)} échoue :\n{(done.stdout + done.stderr)[-3000:]}"
    return None


def main() -> int:
    if not (FIXTURE / "node_modules").is_dir():
        print(f"dépendances absentes : lancer `npm ci` dans {FIXTURE}", file=sys.stderr)
        return 2
    prefixes = tuple(sys.argv[1:]) or ("",)
    prs = [
        pr
        for pr in load_dataset(ROOT / "datasets" / "v1", FIXTURE).prs
        if pr.view.id.startswith(prefixes)
    ]
    if not prs:
        print("aucune PR ne correspond", file=sys.stderr)
        return 2
    failed = 0
    with ThreadPoolExecutor(4) as pool:
        problems = list(pool.map(check, prs))
    for pr, problem in zip(prs, problems, strict=True):
        failed += problem is not None
        print(f"{'ÉCHEC' if problem else 'ok':5}  {pr.view.id}{f' : {problem}' if problem else ''}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
