import pytest

from software_factory.config import Config, ConfigError, load_config_from_commit
from software_factory.risk import assess_change, triage

CONFIG = Config(test_command="pytest")
APPROVED = {"decision": "APPROVED", "receipt_id": "sha256:x", "warnings": []}


def change(repo, files, config=CONFIG):
    repo.write("calc.py", "x = 1\n")
    repo.write("tests/test_calc.py", "def test_x():\n    pass\n")
    base = repo.commit("base")
    for path, content in files.items():
        repo.write(path, content)
    return assess_change(repo.path, base, repo.commit("head"), config)


def rules(risk):
    return {reason["rule"] for reason in risk["reasons"]}


def receipt(verdict="VERIFIED", level="low", heldout=None, checks=()):
    risk = {"level": level, "reasons": [] if level == "low" else [{"rule": "too-large"}]}
    body = {"verdict": verdict, "risk": risk, "heldout": heldout, "checks": list(checks)}
    return {"id": "sha256:x", "body": body}


def test_a_small_tested_change_is_low_risk(repo):
    risk = change(repo, {"calc.py": "x = 2\n", "tests/test_new.py": "def test_y():\n    pass\n"})

    assert risk == {"level": "low", "changed_lines": 4, "reasons": []}


def test_a_change_above_the_line_limit_is_high_risk_whatever_it_contains(repo):
    long_test = "def test_y():\n    pass\n" * 200

    risk = change(repo, {"calc.py": "x = 2\n", "tests/test_new.py": long_test})

    assert risk["level"] == "high"
    assert risk["changed_lines"] == 402
    assert rules(risk) == {"too-large"}


def test_lock_files_do_not_count_as_lines_but_are_a_dependency_change(repo):
    risk = change(repo, {"uv.lock": "package\n" * 5000})

    assert risk["changed_lines"] == 0
    assert rules(risk) == {"sensitive-path"}


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/ci.yml",
        "action.yml",
        "service/pyproject.toml",
        "db/migrations/001_users.sql",
        "src/auth/login.py",
        "Dockerfile",
        "infra/main.tf",
        "CLAUDE.md",
        ".claude/settings.json",
        "sub/.gitattributes",
        "config/.env.example",
    ],
)
def test_sensitive_paths_always_need_a_human(repo, path):
    risk = change(repo, {path: "a\n", "tests/test_new.py": "def test_y():\n    pass\n"})

    assert risk["level"] == "high"
    assert [(r["rule"], r["path"]) for r in risk["reasons"]] == [("sensitive-path", path)]


def test_code_without_any_added_test_is_high_risk_but_documentation_is_not(repo):
    assert rules(change(repo, {"calc.py": "x = 2\n"})) == {"untested-change"}
    assert change(repo, {"README.md": "doc\n"})["level"] == "low"


def test_a_binary_file_cannot_be_judged(repo):
    repo.write("calc.py", "x = 1\n")
    base = repo.commit()
    (repo.path / "blob.bin").write_bytes(b"\0\1\2")

    assert "unreadable-change" in rules(assess_change(repo.path, base, repo.commit(), CONFIG))


def test_a_product_adds_its_own_paths_and_limit(repo):
    repo.write(
        "factory.toml",
        '[tests]\ncommand = "pytest"\n\n'
        '[risk]\nmax_changed_lines = 1\nhuman_paths = ["billing/**"]\n',
    )
    config = load_config_from_commit(repo.path, repo.commit())

    risk = change(repo, {"billing/vat.py": "v = 1\n", ".github/x.yml": "a\n"}, config)

    assert rules(risk) == {"too-large", "sensitive-path", "untested-change"}
    sensitive = {r["path"] for r in risk["reasons"] if r["rule"] == "sensitive-path"}
    assert sensitive == {"billing/vat.py", ".github/x.yml"}


@pytest.mark.parametrize("risk", ["max_changed_lines = 0", 'human_paths = "billing"', "typo = 1"])
def test_a_wrong_risk_section_is_an_error_rather_than_a_silent_default(repo, risk):
    repo.write("factory.toml", f'[tests]\ncommand = "pytest"\n\n[risk]\n{risk}\n')

    with pytest.raises(ConfigError, match="risk"):
        load_config_from_commit(repo.path, repo.commit())


def test_no_human_is_needed_only_when_verified_low_risk_and_judged():
    assert triage(receipt(), APPROVED) == {"human_required": False, "reasons": []}


def test_passing_hidden_tests_also_judge_the_task():
    judged = receipt(heldout={"tree": {}}, checks=[{"name": "heldout", "outcome": "pass"}])

    assert triage(judged, None)["human_required"] is False


@pytest.mark.parametrize(
    ("sealed", "review", "rule"),
    [
        (receipt(), None, "task-not-judged"),
        (receipt(verdict="UNCONFIRMED"), APPROVED, "not-verified"),
        (receipt(level="high"), APPROVED, "too-large"),
        (receipt(), {**APPROVED, "decision": "CHANGES_REQUESTED"}, "review-not-approved"),
        (receipt(), {**APPROVED, "receipt_id": "sha256:other"}, "review-of-another-delivery"),
        (receipt(), {**APPROVED, "warnings": ["same-provider-review"]}, "task-not-judged"),
        ({"id": "sha256:x", "body": {"verdict": "VERIFIED"}}, APPROVED, "risk-not-assessed"),
    ],
)
def test_anything_missing_or_doubtful_calls_a_human(sealed, review, rule):
    result = triage(sealed, review)

    assert result["human_required"] is True
    assert rule in {reason["rule"] for reason in result["reasons"]}


def test_an_empty_delivery_needs_a_human(repo):
    repo.write("calc.py", "x = 1\n")
    commit = repo.commit()

    assert rules(assess_change(repo.path, commit, commit, CONFIG)) == {"empty-change"}
