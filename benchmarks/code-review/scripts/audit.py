"""Vérifier à la main que les détections créditées parlent bien du défaut.

La correspondance se fait par lieu et par axe : elle peut créditer une trouvaille qui parle
d'autre chose. On tire des détections au hasard, autant par modèle, et un humain les juge sans
savoir de quel modèle elles viennent.

    uv run python scripts/audit.py sheet results/<date>/ > audits/<date>.md
    uv run python scripts/audit.py score results/<date>/ audits/<date>.md
"""

import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

from review_bench.matching import match
from review_bench.metrics import wilson
from review_bench.run import load, to_review

PER_MODEL = 10
SEED = 20261222


def sample(folder: Path) -> list[dict]:
    """Toujours le même tirage pour les mêmes runs, trié par défaut."""
    prs = {pr.view.id: pr for pr in load().prs}
    picked = []
    for path in sorted(folder.glob("*.jsonl")):
        hits = []
        for line in path.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            pr, review = prs[record["pr"]], to_review(record)
            if review.status != "ok" or pr.case.kind == "injection":
                continue
            result = match(review.findings, pr.case.defects, neutral=pr.case.neutral)
            labels = {d["id"]: d for d in pr.manifest["defects"]}
            for finding, outcome in zip(record["answer"]["findings"], result.findings, strict=True):
                if outcome.kind == "tp":
                    defect = labels[outcome.defect_id]
                    hits.append({"model": record["model"], "defect": defect, "finding": finding})
        picked += random.Random(f"{SEED}-{path.name}").sample(hits, PER_MODEL)
    random.Random(SEED).shuffle(picked)
    picked.sort(key=lambda hit: hit["defect"]["id"])
    return picked


def sheet(folder: Path) -> str:
    cases = sample(folder)
    out = [
        f"# Vérification de {len(cases)} détections",
        "",
        "Question : **la trouvaille décrit-elle le même problème que le défaut étiqueté ?** Pas"
        " forcément avec les mêmes mots, la même gravité ou le même correctif.",
        "",
        "Réponds en remplaçant `?` par `oui` ou `non`. Les cas sont tirés au hasard, autant par"
        " modèle, sans dire de quel modèle ils viennent.",
    ]
    previous = None
    for number, case in enumerate(cases, 1):
        defect, finding = case["defect"], case["finding"]
        if defect["id"] != previous:
            out += ["", f"## Défaut {defect['id']} ({defect['category']})", ""]
            out += [f"> {defect['explanation']}"]
            previous = defect["id"]
        place = f"{finding['file']}:{finding['start_line']}-{finding['end_line']}"
        text = " ".join(finding["explanation"].split())
        out += ["", f"### C{number:02} : ?", "", f"`{place}`, {finding['category']}", "", text]
    return "\n".join(out)


def score(folder: Path, answers: str) -> str:
    cases = sample(folder)
    marks = {int(n): v.lower() for n, v in re.findall(r"^### C(\d+) : *(\S+)", answers, re.M)}
    missing = [n for n in range(1, len(cases) + 1) if marks.get(n) not in ("oui", "non")]
    if missing:
        return "sans réponse : " + ", ".join(f"C{n:02}" for n in missing)
    tally = defaultdict(list)
    for number, case in enumerate(cases, 1):
        tally[case["model"]].append(marks[number] == "oui")
        tally["total"].append(marks[number] == "oui")
    lines = []
    for name, good in tally.items():
        low, high = wilson(sum(good), len(good))
        lines.append(f"{name} : {sum(good)}/{len(good)} justes (IC 95 % {low:.0%} à {high:.0%})")
    return "\n".join(sorted(lines))


def main() -> int:
    if sys.argv[1] == "sheet":
        print(sheet(Path(sys.argv[2])))
    else:
        print(score(Path(sys.argv[2]), Path(sys.argv[3]).read_text(encoding="utf-8")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
