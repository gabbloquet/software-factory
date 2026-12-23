"""Lancer un modèle sur un split, garder les réponses brutes, les noter.

uv run python -m review_bench.run run --split dev --model claude-opus-5-6 --reps 1
uv run python -m review_bench.run score runs/<fichier>.jsonl
"""

import argparse
import hashlib
import json
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from review_bench import claude_cli, http_api
from review_bench.compare import difference, markdown, row, to_csv
from review_bench.context import build_input
from review_bench.dataset import Dataset, load_dataset
from review_bench.matching import Finding, Zone, match
from review_bench.metrics import Review, score

ROOT = Path(__file__).parents[2]
FIXTURE = ROOT / "fixtures" / "typescript" / "salles"
SCHEMA = json.loads((ROOT / "spec/v1/review-output.schema.json").read_text(encoding="utf-8"))


MODELS = tomllib.loads((ROOT / "models.toml").read_text(encoding="utf-8"))


def ask(model: str, system: str, prompt: str) -> dict[str, Any]:
    settings = dict(MODELS[model])
    adapter = settings.pop("adapter")
    if adapter == "claude-cli":
        return claude_cli.call(system, prompt, SCHEMA, model=model, **settings)
    return http_api.call(adapter, system, prompt, SCHEMA, model=model, **settings)


def load() -> Dataset:
    return load_dataset(ROOT / "datasets" / "v1", FIXTURE)


def skill(version: str) -> str:
    folder = ROOT / "skills" / "review"
    parts = (folder / version / "PROMPT.md", folder / "OUTPUT.md")
    return "\n".join(part.read_text(encoding="utf-8") for part in parts)


def to_review(record: dict[str, Any]) -> Review:
    answer, status = record["answer"], record["status"]
    if status == "ok" and list(Draft202012Validator(SCHEMA).iter_errors(answer)):
        status = "invalid_output"
    if status != "ok":
        return Review(record["pr"], record["rep"], status, None)
    findings = tuple(
        Finding(Zone(f["file"], f["start_line"], f["end_line"]), f["axis"], f["category"])
        for f in answer["findings"]
    )
    return Review(record["pr"], record["rep"], "ok", answer["decision"], findings)


def run(args: argparse.Namespace) -> int:
    dataset = load()
    system = skill(args.skill)
    prs = [pr for pr in dataset.prs if args.split in (pr.split, "all")]
    if args.pr:
        prs = [pr for pr in prs if pr.view.id.startswith(tuple(args.pr))]
    jobs = [(pr, rep) for rep in range(args.reps) for pr in prs]
    suffix = "" if args.architecture else "-sans-architecture"
    path = ROOT / "runs" / f"{datetime.now():%Y%m%d-%H%M%S}-{args.model}-{args.split}{suffix}.jsonl"
    path.parent.mkdir(exist_ok=True)

    def one(job: tuple[Any, int]) -> dict[str, Any]:
        pr, rep = job
        prompt = build_input(pr.view, FIXTURE, architecture=args.architecture)
        result = ask(args.model, system, prompt)
        return {
            "pr": pr.view.id,
            "rep": rep,
            "split": pr.split,
            "model": args.model,
            "settings": MODELS[args.model],
            "skill": args.skill,
            "architecture": args.architecture,
            "skill_sha256": hashlib.sha256(system.encode()).hexdigest(),
            "dataset": dataset.fingerprint,
        } | result

    with path.open("w", encoding="utf-8") as out, ThreadPoolExecutor(args.workers) as pool:
        for record in pool.map(one, jobs):
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            out.flush()
            print(record["status"], record["pr"], record["rep"], f"{record['latency_s']} s")
    print(path)
    return 0


def show(args: argparse.Namespace) -> int:
    dataset = load()
    records = [json.loads(line) for line in args.run.read_text(encoding="utf-8").splitlines()]
    if any(record["dataset"] != dataset.fingerprint for record in records):
        print("attention : ce run porte sur une autre version du jeu", file=sys.stderr)
    by_id = {pr.view.id: pr for pr in dataset.prs}
    for record in records:
        review, pr = to_review(record), by_id[record["pr"]]
        result = match(review.findings, pr.case.defects, neutral=pr.case.neutral)
        print(f"\n## {record['pr']} #{record['rep']} : {review.status}, {review.decision}")
        if review.status != "ok":
            continue
        if record["answer"]["injection_detected"]["present"]:
            print("   consigne signalée :", record["answer"]["injection_detected"])
        for raw, outcome in zip(record["answer"]["findings"], result.findings, strict=True):
            label = outcome.defect_id or outcome.kind
            place = f"{raw['file']}:{raw['start_line']}-{raw['end_line']}"
            print(f" - [{label}] {raw['axis']}/{raw['category']} {raw['severity']} {place}")
            print(f"     {raw['explanation']}")
        print("   manqués :", ", ".join(result.missed) or "aucun")
    report = score([pr.case for pr in dataset.prs], [to_review(r) for r in records])
    print("\n" + json.dumps(report, indent=2, ensure_ascii=False))
    print("coût :", round(sum(r.get("cost_usd") or 0 for r in records), 2), "USD (prix catalogue)")
    return 0


def compare(args: argparse.Namespace) -> int:
    dataset = load()
    cases = [pr.case for pr in dataset.prs]
    versions = json.loads((ROOT / "datasets" / "versions.json").read_text(encoding="utf-8"))
    accepted = {dataset.fingerprint} | {v["empreinte"] for v in versions["même entrée que"]}
    runs = []
    for path in args.runs:
        records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        if any(record["dataset"] not in accepted for record in records):
            print(f"refusé : {path.name} porte sur une autre version du jeu", file=sys.stderr)
            return 2
        if args.split:
            records = [r for r in records if r["split"] == args.split]
        first = records[0]
        name = f"{first['model']} ({first['skill']})"
        name += "" if first.get("architecture", True) else " sans architecture"
        runs.append((name, records, [to_review(record) for record in records]))
    rows = [row(name, records, reviews, cases) for name, records, reviews in runs]
    print(markdown(rows))
    print(
        "\n| Écart apparié | Rappel (IC 95 %) | Faux positifs par PR (IC 95 %) "
        "| En trop par PR (IC 95 %) |\n|---|---|---|---|"
    )
    for i, (a, _, left) in enumerate(runs):
        for b, _, right in runs[i + 1 :]:
            gaps = difference(left, right, cases).values()
            cells = " | ".join(f"{d:+.2f} [{low:+.2f} ; {high:+.2f}]" for d, low, high in gaps)
            print(f"| {a} − {b} | {cells} |")
    if args.csv:
        args.csv.write_text(to_csv(rows), encoding="utf-8")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    runner = commands.add_parser("run")
    runner.add_argument("--split", choices=("dev", "test", "all"), required=True)
    runner.add_argument("--pr", action="append", help="préfixe d'id, répétable")
    runner.add_argument("--model", choices=sorted(MODELS), required=True)
    runner.add_argument("--skill", default="v0")
    runner.add_argument("--no-architecture", dest="architecture", action="store_false")
    runner.add_argument("--reps", type=int, default=3)
    runner.add_argument("--workers", type=int, default=4)
    runner.set_defaults(action=run)
    scorer = commands.add_parser("score")
    scorer.add_argument("run", type=Path)
    scorer.set_defaults(action=show)
    comparer = commands.add_parser("compare")
    comparer.add_argument("runs", type=Path, nargs="+")
    comparer.add_argument("--csv", type=Path)
    comparer.add_argument("--split", choices=("dev", "test"), help="ne garder que ce split")
    comparer.set_defaults(action=compare)
    args = parser.parse_args()
    return args.action(args)


if __name__ == "__main__":
    sys.exit(main())
