"""`factory verify` et `factory check-receipt`.

Codes de sortie de `verify` : 0 VERIFIED, 1 FAILED, 2 UNCONFIRMED.
Codes de sortie de `check-receipt` : 0 VALID, 1 STALE, 2 TAMPERED, 3 intact mais non VERIFIED.
La clé de signature vient de `FACTORY_HMAC_KEY` (secret de CI, jamais lisible par l'agent).
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from software_factory.receipt import ReceiptStatus, check_receipt
from software_factory.snapshot import tree_of_commit
from software_factory.verify import verify

VERIFY_EXIT = {"VERIFIED": 0, "FAILED": 1, "UNCONFIRMED": 2}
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
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n")
    body = receipt["body"]
    for check in body["checks"]:
        print(f"{check['outcome']:>5}  {check['name']}")
    for issue in body["issues"]:
        print(f"{issue['level']:>7}  {issue['rule']}  {issue['path']}")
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="factory")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("verify", help="rejoue la preuve et scelle un reçu")
    run.add_argument("--repo", default=".")
    run.add_argument("--base", required=True)
    run.add_argument("--head", default="HEAD")
    run.add_argument("--claim", help="proof.json écrit par l'agent")
    run.add_argument("--heldout", help="répertoire de tests que l'agent n'a jamais vus")
    run.add_argument("--out", default=".factory/receipt.json")
    run.set_defaults(handler=_verify)

    check = commands.add_parser("check-receipt", help="vérifie un reçu contre un commit")
    check.add_argument("receipt")
    check.add_argument("--repo", default=".")
    check.add_argument("--head", default="HEAD")
    check.add_argument("--require-verified", action="store_true")
    check.set_defaults(handler=_check_receipt)

    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
