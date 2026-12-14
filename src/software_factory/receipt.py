"""Reçu de vérification : un corps canonique, son empreinte, et une signature HMAC.

L'empreinte rend toute retouche visible. La signature, calculée avec une clé que l'agent
ne lit pas (secret de CI), empêche de fabriquer un reçu cohérent de toutes pièces.
"""

import copy
import hashlib
import hmac
import json
from enum import StrEnum
from typing import Any


class ReceiptError(Exception):
    pass


class ReceiptStatus(StrEnum):
    VALID = "VALID"
    STALE = "STALE"
    TAMPERED = "TAMPERED"


def _canonical(body: dict[str, Any]) -> bytes:
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _digest(body: dict[str, Any]) -> str:
    return "sha256:" + hashlib.sha256(_canonical(body)).hexdigest()


def _signature(receipt_id: str, key: bytes) -> str:
    return hmac.new(key, receipt_id.encode(), hashlib.sha256).hexdigest()


def seal(body: dict[str, Any], key: bytes | None) -> dict[str, Any]:
    frozen = copy.deepcopy(body)
    receipt: dict[str, Any] = {"id": _digest(frozen), "body": frozen}
    if key is not None:
        receipt["hmac_sha256"] = _signature(receipt["id"], key)
    return receipt


def sign(receipt: dict[str, Any], key: bytes) -> dict[str, Any]:
    """Signe après coup un reçu scellé sans clé, s'il n'a pas été retouché depuis.

    En CI, la vérification tourne sans la clé (le code vérifié ne peut pas la lire) ;
    une étape séparée signe ensuite.
    """
    if receipt.get("id") != _digest(receipt.get("body", {})):
        raise ReceiptError("le corps du reçu ne correspond plus à son empreinte")
    return seal(receipt["body"], key)


def check_receipt(
    receipt: dict[str, Any], current_tree: dict[str, str], key: bytes | None
) -> ReceiptStatus:
    body = receipt.get("body", {})
    if receipt.get("id") != _digest(body):
        return ReceiptStatus.TAMPERED
    if key is not None:
        signature = receipt.get("hmac_sha256")
        if not signature or not hmac.compare_digest(signature, _signature(receipt["id"], key)):
            return ReceiptStatus.TAMPERED
    if body.get("head", {}).get("tree") != current_tree:
        return ReceiptStatus.STALE
    return ReceiptStatus.VALID
