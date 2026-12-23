"""Archiver des runs dans results/, sans l'enveloppe du fournisseur ni donnée personnelle.

Garde ce qui sert à renoter : la réponse structurée, mot pour mot, et ce qui a été servi, le
statut, les tokens, le coût. Retire `raw` (identifiants de session, signatures). Refuse d'écrire
si une clé, un jeton ou une adresse e-mail reste.

    uv run python scripts/archive.py results/<date>/ runs/<fichier>.jsonl …
"""

import json
import os
import re
import sys
from pathlib import Path

KEPT = (
    "pr", "rep", "split", "model", "settings", "skill", "skill_sha256", "architecture", "dataset",
    "status", "answer", "attempts", "latency_s", "served_models", "usage", "cost_usd",
)  # fmt: skip
TOKENS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
SUSPECT = re.compile(
    r"[\w.+-]+@[\w-]+\.\w+|sk-[\w-]{16,}|AIza[\w-]{30,}|ya29\.|Bearer [\w-]{16,}"
    r"|/Users/\w+|/home/\w+"
)
FIXTURE_MAILS = re.compile(r"[\w.+-]+@example\.(org|com|net)")


def clean(record: dict) -> dict:
    kept = {key: record[key] for key in KEPT if key in record}
    kept["usage"] = {k: v for k, v in (record.get("usage") or {}).items() if k in TOKENS}
    return kept


def problems(text: str) -> list[str]:
    found = [m[0][:12] + "…" for m in SUSPECT.finditer(text) if not FIXTURE_MAILS.fullmatch(m[0])]
    for name, value in os.environ.items():
        if name.endswith(("_KEY", "_TOKEN", "_SECRET")) and len(value) >= 8 and value in text:
            found.append(f"valeur de {name}")
    return sorted(set(found))


def main() -> int:
    target, sources = Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]]
    outputs = {}
    for source in sources:
        lines = source.read_text(encoding="utf-8").splitlines()
        records = [clean(json.loads(line)) for line in lines]
        text = "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n"
        if found := problems(text):
            print(f"refusé : {source.name} contient {', '.join(found)}", file=sys.stderr)
            return 1
        outputs[f"{records[0]['model']}.jsonl"] = text
    if len(outputs) != len(sources):
        print("refusé : deux runs du même modèle s'écraseraient", file=sys.stderr)
        return 1
    target.mkdir(parents=True, exist_ok=True)
    for name, text in outputs.items():
        (target / name).write_text(text, encoding="utf-8")
        print(target / name, f"{len(text) // 1024} Kio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
