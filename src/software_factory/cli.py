"""`factory verify`, `seal`, `check-receipt`, `review`, `triage` et `loop`.

Codes de sortie de `verify` : 0 VERIFIED, 1 FAILED, 2 UNCONFIRMED.
Codes de sortie de `check-receipt` : 0 VALID, 1 STALE, 2 TAMPERED, 3 intact mais non VERIFIED.
Codes de sortie de `seal` : 0 signé, 1 reçu d'un autre commit, 2 reçu retouché ou clé absente.
Codes de sortie de `review` : 0 APPROVED, 1 CHANGES_REQUESTED, 2 SKIPPED, 3 reçu non valide,
4 aucun relecteur possible, 5 relecteur en panne.
Codes de sortie de `triage` : 0 humain non requis, 1 humain requis, 3 reçu non valide.
Codes de sortie de `loop` : 0 DELIVERED, 1 arrêt sans livraison, 2 panne de l'auteur ou de la revue.
La clé de signature vient de `FACTORY_HMAC_KEY` (secret de CI, jamais lisible par l'agent).
"""

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from software_factory.agents import AgentError
from software_factory.config import Config, load_config_file, load_config_from_commit
from software_factory.git import diff
from software_factory.receipt import ReceiptError, ReceiptStatus, check_receipt, sign
from software_factory.snapshot import tree_of_commit
from software_factory.verify import verify

MUTANTS_HELP = "teste les tests : nombre maximal de mutants, un passage des tests chacun"
VERIFY_EXIT = {"VERIFIED": 0, "FAILED": 1, "UNCONFIRMED": 2}
REVIEW_EXIT = {"APPROVED": 0, "CHANGES_REQUESTED": 1, "SKIPPED": 2}
LOOP_EXIT = {"DELIVERED": 0, "AUTHOR_ERROR": 2, "REVIEW_ERROR": 2}
CHECK_EXIT = {ReceiptStatus.VALID: 0, ReceiptStatus.STALE: 1, ReceiptStatus.TAMPERED: 2}


def _key() -> bytes | None:
    value = os.environ.get("FACTORY_HMAC_KEY")
    return value.encode() if value else None


def _commit(repository: Path, ref: str) -> str:
    return subprocess.run(
        ["git", "rev-parse", "--verify", f"{ref}^{{commit}}"],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _print_mutation(result: dict[str, Any]) -> None:
    if result["status"] != "measured":
        print(f"mutation: {result['status']}")
        return
    undo = {True: "repéré", False: "PAS repéré", None: "sans objet"}[result["undo_caught"]]
    print(
        f"mutation: {result['killed']}/{result['total']} mutants repérés "
        f"({result['candidates']} possibles)  changement défait: {undo}"
    )
    for survivor in result["survivors"]:
        print(f"  survit  {survivor['path']}:{survivor['line']}  {survivor['change']}")


def _verify(args: argparse.Namespace) -> int:
    repository = Path(args.repo).resolve()
    claim = json.loads(Path(args.claim).read_text()) if args.claim else None
    receipt = verify(
        repository,
        _commit(repository, args.base),
        _commit(repository, args.head),
        claim=claim,
        heldout=Path(args.heldout).resolve() if args.heldout else None,
        key=_key(),
        mutants=args.mutants,
        config=load_config_file(Path(args.config)) if args.config else None,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n")
    body = receipt["body"]
    for check in body["checks"]:
        print(f"{check['outcome']:>5}  {check['name']}")
    for issue in body["issues"]:
        print(f"{issue['level']:>7}  {issue['rule']}  {issue['path']}")
    if body["mutation"]:
        _print_mutation(body["mutation"])
    print(f"verdict: {body['verdict']}  claim: {body['claim_check']}  receipt: {out}")
    return VERIFY_EXIT[body["verdict"]]


def _check_receipt(args: argparse.Namespace) -> int:
    repository = Path(args.repo).resolve()
    receipt = json.loads(Path(args.receipt).read_text())
    tree = tree_of_commit(repository, _commit(repository, args.head))
    status = check_receipt(receipt, tree, _key())
    print(status.value)
    if status is ReceiptStatus.VALID and args.require_verified:
        if receipt["body"].get("verdict") != "VERIFIED":
            print(f"verdict: {receipt['body'].get('verdict')}")
            return 3
    return CHECK_EXIT[status]


def _seal(args: argparse.Namespace) -> int:
    key = _key()
    if key is None:
        print("FACTORY_HMAC_KEY absent")
        return 2
    repository = Path(args.repo).resolve()
    path = Path(args.receipt)
    receipt = json.loads(path.read_text())
    tree = tree_of_commit(repository, _commit(repository, args.head))
    if receipt.get("body", {}).get("head", {}).get("tree") != tree:
        print("STALE: le reçu ne correspond pas à ce commit")
        return 1
    try:
        signed = sign(receipt, key)
    except ReceiptError as error:
        print(f"TAMPERED: {error}")
        return 2
    path.write_text(json.dumps(signed, indent=2, ensure_ascii=False) + "\n")
    print(f"signé : {signed['id']}")
    return 0


def _reviewer(args: argparse.Namespace, config: Config) -> tuple[Any, str]:
    """Le relecteur et le fournisseur de l'auteur : la ligne de commande, sinon factory.toml."""
    from software_factory.agents import AUTHORS, choose_reviewer, make_reviewer

    author = args.author or config.author
    spec = choose_reviewer(
        author, args.reviewer or config.reviewer, allow_same_provider=args.allow_same_provider
    )
    print(f"auteur : {AUTHORS[author].label}  relecteur : {spec.label}")
    return make_reviewer(spec, args.review_model), AUTHORS[author].provider


def _review(args: argparse.Namespace) -> int:
    from software_factory.review import review_delivery

    repository = Path(args.repo).resolve()
    receipt = json.loads(Path(args.receipt).read_text())
    body = receipt.get("body", {})
    head = body.get("head", {}).get("commit", "")
    status = check_receipt(receipt, tree_of_commit(repository, head), _key())
    if status is not ReceiptStatus.VALID:
        print(f"receipt {status.value}: no review")
        return 3
    changes = diff(repository, body["base"]["commit"], head)
    config = load_config_from_commit(repository, body["base"]["commit"])
    try:
        reviewer, author_provider = _reviewer(args, config)
    except AgentError as error:
        print(f"pas de revue : {error}")
        return 4
    try:
        result = review_delivery(
            receipt,
            changes,
            reviewer,
            author_provider=author_provider,
            task=Path(args.task).read_text() if args.task else None,
        )
    except Exception as error:  # quota, réseau, réponse illisible : pas de revue, pas de crash
        print(f"relecteur en panne : {type(error).__name__}: {error}")
        return 5
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    for finding in result["blocking"] + result["minor"]:
        print(f"{finding['severity']:>8}  {finding['file']}  {finding['summary']}")
    print(f"decision: {result['decision']}  warnings: {result['warnings']}  review: {out}")
    return REVIEW_EXIT[result["decision"]]


def _print_triage(result: dict[str, Any]) -> None:
    print("humain : " + ("requis" if result["human_required"] else "non requis"))
    for reason in result["reasons"]:
        path = f"  {reason['path']}" if reason["path"] else ""
        print(f"  {reason['rule']}{path}  {reason['detail']}")


def _triage(args: argparse.Namespace) -> int:
    from software_factory.risk import triage

    repository = Path(args.repo).resolve()
    receipt = json.loads(Path(args.receipt).read_text())
    tree = tree_of_commit(repository, _commit(repository, args.head))
    status = check_receipt(receipt, tree, _key())
    if status is not ReceiptStatus.VALID:
        print(f"reçu {status.value} : pas de tri")
        return 3
    result = triage(receipt, json.loads(Path(args.review).read_text()) if args.review else None)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    _print_triage(result)
    return int(result["human_required"])


def _loop(args: argparse.Namespace) -> int:
    from software_factory import author
    from software_factory.loop import run_loop

    repository = Path(args.repo).resolve()
    base = _commit(repository, args.base)
    config = load_config_from_commit(repository, base)
    reviewer = None
    if args.review:
        try:
            reviewer, _ = _reviewer(args, config)
        except AgentError as error:
            print(f"pas de boucle : {error}")
            return 2
    run = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(args.out or f".factory/loop-{run}")
    result = run_loop(
        repository,
        base,
        Path(args.task).read_text(),
        author.make_author(
            args.author or config.author,
            [config.test_command, *config.gates.values()],
            model=args.model,
            max_budget_usd=args.max_budget_usd,
        ),
        max_turns=args.max_turns,
        reviewer=reviewer,
        heldout=Path(args.heldout).resolve() if args.heldout else None,
        mutants=args.mutants,
        branch=args.branch or f"factory/{run}",
        out=out,
    )
    for turn in result["turns"]:
        claim = (turn["claim"] or {}).get("status", "-")
        print(
            f"tour {turn['turn']}  déclaré: {claim}  verdict: {turn['verdict'] or '-'}  "
            f"revue: {turn['decision'] or '-'}  {turn['cost_usd']:.4f} $"
            + (f"  {turn['error']}" if turn["error"] else "")
        )
    print(
        f"statut: {result['status']}  fausses-vertes: {result['false_greens']}  "
        f"coût: {result['cost_usd']:.4f} $  branche: {result['branch']}  détail: {out}"
    )
    if result["status"] == "DELIVERED":
        _print_triage(result["triage"])
    return LOOP_EXIT.get(result["status"], 1)


def _ask(question: str, choices: list[tuple[str, str]], default: int = 1) -> str:
    print(question)
    for number, (_, label) in enumerate(choices, 1):
        print(f"  {number}. {label}")
    while True:
        answer = input(f"Choix [{default}] : ").strip() or str(default)
        if answer.isdigit() and 1 <= int(answer) <= len(choices):
            return choices[int(answer) - 1][0]
        print(f"Réponds par un nombre entre 1 et {len(choices)}.")


def _init(args: argparse.Namespace) -> int:
    from software_factory.agents import AUTHORS, REVIEWERS, available_clis

    path = Path(args.repo) / "factory.toml"
    existing = path.read_text() if path.exists() else ""
    if "[agents]" in existing:
        print(f"{path} a déjà une section [agents] : modifie-la à la main.")
        return 1
    if not existing:
        command = input("Commande qui lance les tests : ").strip()
        existing = f"[tests]\ncommand = {json.dumps(command)}\n"
    author = _ask("Quel agent écrit le code ?", [(name, a.label) for name, a in AUTHORS.items()])
    clis = available_clis()
    options = []
    for name in AUTHORS[author].reviewers:
        spec = REVIEWERS[name]
        missing = spec.missing(os.environ, clis)
        options.append((name, f"{spec.label}" + (f" (il manque {missing})" if missing else "")))
    ready = [
        n for n, (name, _) in enumerate(options, 1) if not REVIEWERS[name].missing(os.environ, clis)
    ]
    reviewer = _ask(
        f"Qui relit ? (un autre fournisseur que {AUTHORS[author].label})",
        options,
        default=ready[0] if ready else 1,
    )
    section = f'\n[agents]\nauthor = "{author}"\nreviewer = "{reviewer}"\n'
    path.write_text(existing.rstrip("\n") + "\n" + section)
    print(f"Écrit dans {path} : {AUTHORS[author].label} écrit, {REVIEWERS[reviewer].label} relit.")
    return 0


def _agent_options(parser: argparse.ArgumentParser) -> None:
    from software_factory.agents import AUTHORS, REVIEWERS

    parser.add_argument("--author", choices=AUTHORS, help="qui a écrit (défaut : factory.toml)")
    parser.add_argument(
        "--reviewer",
        choices=REVIEWERS,
        help="qui relit (défaut : factory.toml, sinon un autre fournisseur disponible)",
    )
    parser.add_argument("--review-model", help="modèle du relecteur (défaut : celui du relecteur)")
    parser.add_argument(
        "--allow-same-provider",
        action="store_true",
        help="accepter un relecteur du même fournisseur que l'auteur (un humain sera requis)",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="factory")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("verify", help="rejoue la preuve et scelle un reçu")
    run.add_argument("--repo", default=".")
    run.add_argument("--base", required=True)
    run.add_argument("--head", default="HEAD")
    run.add_argument("--claim", help="proof.json écrit par l'agent")
    run.add_argument("--heldout", help="répertoire de tests que l'agent n'a jamais vus")
    run.add_argument("--mutants", type=int, default=0, help=MUTANTS_HELP)
    run.add_argument(
        "--config", help="factory.toml hors du dépôt, pour juger un historique qui n'en a pas"
    )
    run.add_argument("--out", default=".factory/receipt.json")
    run.set_defaults(handler=_verify)

    check = commands.add_parser("check-receipt", help="vérifie un reçu contre un commit")
    check.add_argument("receipt")
    check.add_argument("--repo", default=".")
    check.add_argument("--head", default="HEAD")
    check.add_argument("--require-verified", action="store_true")
    check.set_defaults(handler=_check_receipt)

    seal_ = commands.add_parser("seal", help="signe un reçu produit sans clé (étape séparée)")
    seal_.add_argument("receipt")
    seal_.add_argument("--repo", default=".")
    seal_.add_argument("--head", default="HEAD")
    seal_.set_defaults(handler=_seal)

    review = commands.add_parser("review", help="revue par un autre fournisseur (Gemini)")
    review.add_argument("receipt")
    review.add_argument("--repo", default=".")
    review.add_argument("--task", help="fichier décrivant la tâche demandée à l'agent")
    _agent_options(review)
    review.add_argument("--out", default=".factory/review.json")
    review.set_defaults(handler=_review)

    sort = commands.add_parser("triage", help="dit si un humain doit relire (règles fixes)")
    sort.add_argument("receipt")
    sort.add_argument("--repo", default=".")
    sort.add_argument("--head", default="HEAD")
    sort.add_argument("--review", help="review.json écrit par factory review")
    sort.add_argument("--out", help="écrit aussi le résultat en JSON")
    sort.set_defaults(handler=_triage)

    loop = commands.add_parser("loop", help="écrit, vérifie et corrige jusqu'au vert (claude -p)")
    loop.add_argument("--task", required=True, help="fichier décrivant la tâche")
    loop.add_argument("--repo", default=".")
    loop.add_argument("--base", default="HEAD")
    loop.add_argument("--max-turns", type=int, default=3)
    loop.add_argument("--model", help="modèle de l'auteur (défaut : celui de son CLI)")
    loop.add_argument("--max-budget-usd", type=float, default=1.0, help="plafond par tour")
    loop.add_argument("--review", action="store_true", help="revue par un autre fournisseur")
    _agent_options(loop)
    loop.add_argument("--heldout", help="tests cachés : l'auteur sait seulement s'ils échouent")
    loop.add_argument("--mutants", type=int, default=0, help=MUTANTS_HELP)
    loop.add_argument("--branch", help="branche locale du résultat (défaut : factory/<date>)")
    loop.add_argument("--out", help="reçus et loop.json (défaut : .factory/loop-<date>)")
    loop.set_defaults(handler=_loop)

    init = commands.add_parser("init", help="demande qui écrit et qui relit, écrit factory.toml")
    init.add_argument("--repo", default=".")
    init.set_defaults(handler=_init)

    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
