from software_factory.receipt import ReceiptStatus, check_receipt, seal

BODY = {
    "verdict": "VERIFIED",
    "head": {"commit": "abc", "tree": {"calc.py": "h1"}},
    "commands": [{"name": "tests", "exit_code": 0}],
}


def test_seal_gives_an_id_that_depends_only_on_the_content():
    first = seal(BODY, key=None)
    second = seal({"commands": BODY["commands"], "head": BODY["head"], "verdict": "VERIFIED"}, None)

    assert first["id"].startswith("sha256:")
    assert first["id"] == second["id"]


def test_an_intact_unsigned_receipt_is_valid_for_its_tree():
    receipt = seal(BODY, key=None)

    assert check_receipt(receipt, current_tree={"calc.py": "h1"}, key=None) == ReceiptStatus.VALID


def test_editing_the_body_breaks_the_receipt():
    receipt = seal(BODY, key=None)
    receipt["body"]["verdict"] = "REFUTED"
    receipt["body"]["commands"][0]["exit_code"] = 1

    assert (
        check_receipt(receipt, current_tree={"calc.py": "h1"}, key=None) == ReceiptStatus.TAMPERED
    )


def test_recomputing_the_id_without_the_key_is_caught_by_the_signature():
    receipt = seal(BODY, key=b"secret-in-ci")
    forged = seal({**BODY, "verdict": "VERIFIED", "commands": []}, key=None)
    forged["hmac_sha256"] = receipt["hmac_sha256"]

    assert check_receipt(forged, current_tree={"calc.py": "h1"}, key=b"secret-in-ci") == (
        ReceiptStatus.TAMPERED
    )


def test_a_signed_receipt_without_signature_is_tampered_when_a_key_is_expected():
    receipt = seal(BODY, key=None)

    assert check_receipt(receipt, current_tree={"calc.py": "h1"}, key=b"k") == (
        ReceiptStatus.TAMPERED
    )


def test_a_receipt_for_another_tree_is_stale():
    receipt = seal(BODY, key=b"k")

    status = check_receipt(receipt, current_tree={"calc.py": "h2"}, key=b"k")

    assert status == ReceiptStatus.STALE


def test_sealing_does_not_share_state_with_the_caller():
    body = {"verdict": "VERIFIED", "head": {"tree": {}}}
    receipt = seal(body, key=None)

    receipt["body"]["verdict"] = "REFUTED"

    assert body["verdict"] == "VERIFIED"


def test_signing_an_unsigned_receipt_later_gives_the_same_result_as_sealing_with_the_key():
    from software_factory.receipt import sign

    assert sign(seal(BODY, key=None), key=b"k") == seal(BODY, key=b"k")


def test_signing_refuses_a_receipt_edited_since_it_was_sealed():
    import pytest

    from software_factory.receipt import ReceiptError, sign

    receipt = seal(BODY, key=None)
    receipt["body"]["verdict"] = "FAILED"

    with pytest.raises(ReceiptError):
        sign(receipt, key=b"k")
