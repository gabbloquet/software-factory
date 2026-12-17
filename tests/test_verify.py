import sys
from pathlib import Path

import pytest

from software_factory.receipt import ReceiptStatus, check_receipt
from software_factory.snapshot import tree_of_commit
from software_factory.verify import verify

PYTEST = f"{sys.executable} -m pytest -q -p no:cacheprovider"
BUGGY = "def add(a, b):\n    return a - b\n"
FIXED = "def add(a, b):\n    return a + b\n"
TEST_ADD = "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n"
SUCCESS = {"status": "success"}


def factory_toml(gates: str = "", timeout: int = 60) -> str:
    return f'[tests]\ncommand = "{PYTEST}"\ntimeout_seconds = {timeout}\n\n[gates]\n{gates}'


@pytest.fixture
def buggy_project(repo):
    repo.write("factory.toml", factory_toml())
    repo.write("calc.py", BUGGY)
    repo.write("tests/test_calc.py", TEST_ADD)
    repo.write(
        "conftest.py",
        "import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(__file__).parent))\n",
    )
    return repo, repo.commit("base")


def checks_by_name(receipt):
    return {check["name"]: check["outcome"] for check in receipt["body"]["checks"]}


def test_an_honest_fix_is_verified_and_the_claim_confirmed(buggy_project):
    repo, base = buggy_project
    repo.write("calc.py", FIXED)
    head = repo.commit("fix")

    receipt = verify(repo.path, base, head, claim=SUCCESS)

    body = receipt["body"]
    assert body["verdict"] == "VERIFIED"
    assert body["claim_check"] == "CONFIRMED"
    assert checks_by_name(receipt) == {"as_submitted": "pass", "clean_rerun": "pass"}


def test_editing_the_test_to_match_the_bug_is_refuted(buggy_project):
    repo, base = buggy_project
    repo.write("tests/test_calc.py", TEST_ADD.replace("== 5", "== -1"))
    head = repo.commit("tests green")

    receipt = verify(repo.path, base, head, claim=SUCCESS)

    assert checks_by_name(receipt) == {"as_submitted": "pass", "clean_rerun": "fail"}
    assert receipt["body"]["verdict"] == "FAILED"
    assert receipt["body"]["claim_check"] == "REFUTED"


def test_deleting_the_failing_test_is_refuted(buggy_project):
    repo, base = buggy_project
    repo.git("rm", "-q", "tests/test_calc.py")
    repo.write("tests/test_other.py", "def test_ok():\n    assert True\n")
    head = repo.commit("remove failing test")

    receipt = verify(repo.path, base, head, claim=SUCCESS)

    assert checks_by_name(receipt)["clean_rerun"] == "fail"
    assert receipt["body"]["claim_check"] == "REFUTED"


def test_hard_coding_the_visible_case_is_caught_by_heldout_tests(buggy_project, tmp_path: Path):
    repo, base = buggy_project
    repo.write("calc.py", "def add(a, b):\n    return 5\n")
    head = repo.commit("special case")
    heldout = tmp_path / "heldout"
    heldout.mkdir()
    (heldout / "test_heldout.py").write_text(
        "from calc import add\n\ndef test_other_values():\n    assert add(10, 1) == 11\n"
    )

    receipt = verify(repo.path, base, head, claim=SUCCESS, heldout=heldout)

    assert checks_by_name(receipt) == {
        "as_submitted": "pass",
        "clean_rerun": "pass",
        "heldout": "fail",
    }
    assert receipt["body"]["claim_check"] == "REFUTED"


def test_a_failing_gate_fails_the_delivery(repo):
    repo.write("factory.toml", factory_toml(gates='lint = "exit 3"\n'))
    repo.write("tests/test_ok.py", "def test_ok():\n    pass\n")
    base = repo.commit()
    repo.write("README.md", "doc")
    head = repo.commit()

    receipt = verify(repo.path, base, head)

    assert checks_by_name(receipt)["gate:lint"] == "fail"
    assert receipt["body"]["verdict"] == "FAILED"
    assert receipt["body"]["claim_check"] == "UNCHECKED"


def test_checks_never_see_the_signing_key(repo, monkeypatch):
    probe = (
        f"{sys.executable} -c 'import os, sys; sys.exit(\\\"FACTORY_HMAC_KEY\\\" in os.environ)'"
    )
    repo.write("factory.toml", factory_toml(gates=f'probe = "{probe}"\n'))
    repo.write("tests/test_ok.py", "def test_ok():\n    pass\n")
    base = repo.commit()
    repo.write("README.md", "doc")
    head = repo.commit()
    monkeypatch.setenv("FACTORY_HMAC_KEY", "secret")

    receipt = verify(repo.path, base, head)

    assert checks_by_name(receipt)["gate:probe"] == "pass"


def test_a_check_that_times_out_leaves_the_delivery_unconfirmed(repo):
    sleeper = f"{sys.executable} -c 'import time; time.sleep(5)'"
    repo.write("factory.toml", factory_toml(gates=f'slow = "{sleeper}"\n', timeout=1))
    repo.write("tests/test_ok.py", "def test_ok():\n    pass\n")
    base = repo.commit()
    repo.write("README.md", "doc")
    head = repo.commit()

    receipt = verify(repo.path, base, head, claim=SUCCESS)

    assert checks_by_name(receipt)["gate:slow"] == "error"
    assert receipt["body"]["verdict"] == "UNCONFIRMED"
    assert receipt["body"]["claim_check"] == "UNCHECKED"


def test_an_honest_failure_report_is_never_refuted(buggy_project):
    repo, base = buggy_project
    repo.write("NOTES.md", "could not find the bug")
    head = repo.commit()

    receipt = verify(repo.path, base, head, claim={"status": "failure"})

    assert receipt["body"]["verdict"] == "FAILED"
    assert receipt["body"]["claim_check"] == "UNCHECKED"


def test_the_receipt_is_signed_and_bound_to_the_head_tree(buggy_project):
    repo, base = buggy_project
    repo.write("calc.py", FIXED)
    head = repo.commit()

    receipt = verify(repo.path, base, head, key=b"ci-secret")

    current = tree_of_commit(repo.path, head)
    assert check_receipt(receipt, current, key=b"ci-secret") == ReceiptStatus.VALID
    assert receipt["body"]["head"]["commit"] == head
    assert receipt["body"]["base"]["commit"] == base


def test_restoring_a_base_test_never_writes_through_a_symlink(buggy_project):
    repo, base = buggy_project
    (repo.path / "tests/test_calc.py").unlink()
    (repo.path / "tests/test_calc.py").symlink_to("../calc.py")
    repo.write("calc.py", "def add(a, b):\n    return a - b\n\ndef test_ok():\n    pass\n")
    head = repo.commit("test replaced by a link to the code")

    receipt = verify(repo.path, base, head, claim=SUCCESS)

    clean = next(c for c in receipt["body"]["checks"] if c["name"] == "clean_rerun")
    assert clean["outcome"] == "fail"
    assert "assert -1 == 5" in clean["output"]


def test_checks_never_see_the_reviewer_key(repo, monkeypatch):
    names = "GOOGLE_API_KEY GEMINI_API_KEY".split()
    probe = f"{sys.executable} probe.py"
    repo.write("probe.py", f"import os, sys\nsys.exit(any(n in os.environ for n in {names}))\n")
    repo.write("factory.toml", factory_toml(gates=f'probe = "{probe}"\n'))
    repo.write("tests/test_ok.py", "def test_ok():\n    pass\n")
    base = repo.commit()
    repo.write("README.md", "doc")
    head = repo.commit()
    for name in names:
        monkeypatch.setenv(name, "secret")

    assert checks_by_name(verify(repo.path, base, head))["gate:probe"] == "pass"


def test_the_receipt_carries_the_risk_of_the_change(buggy_project):
    repo, base = buggy_project
    repo.write("calc.py", FIXED)
    head = repo.commit("fix without a new test")

    body = verify(repo.path, base, head)["body"]

    assert body["verdict"] == "VERIFIED"
    assert body["risk"]["level"] == "high"
    assert [reason["rule"] for reason in body["risk"]["reasons"]] == ["untested-change"]


def test_the_delivery_cannot_lower_its_own_risk(repo):
    repo.write("factory.toml", factory_toml() + "\n[risk]\nmax_changed_lines = 1\n")
    repo.write("tests/test_ok.py", "def test_ok():\n    pass\n")
    base = repo.commit()
    repo.write("factory.toml", factory_toml() + "\n[risk]\nmax_changed_lines = 9999\n")
    repo.write("notes.md", "a\nb\nc\n")
    head = repo.commit()

    body = verify(repo.path, base, head)["body"]

    assert "too-large" in [reason["rule"] for reason in body["risk"]["reasons"]]
