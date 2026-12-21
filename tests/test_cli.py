import json
import sys

from software_factory.cli import main

PYTEST = f"{sys.executable} -m pytest -q -p no:cacheprovider"


def project(repo):
    repo.write("factory.toml", f'[tests]\ncommand = "{PYTEST}"\n')
    repo.write("calc.py", "def add(a, b):\n    return a - b\n")
    repo.write(
        "tests/test_calc.py", "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n"
    )
    repo.write(
        "conftest.py",
        "import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(__file__).parent))\n",
    )
    return repo.commit("base")


def test_verify_writes_a_signed_receipt_and_exits_by_verdict(repo, tmp_path, monkeypatch, capsys):
    project(repo)
    repo.write("calc.py", "def add(a, b):\n    return a + b\n")
    repo.commit("fix")
    receipt_path = tmp_path / "receipt.json"
    monkeypatch.setenv("FACTORY_HMAC_KEY", "ci-secret")

    code = main(
        [
            "verify",
            "--repo",
            str(repo.path),
            "--base",
            "HEAD~1",
            "--head",
            "HEAD",
            "--out",
            str(receipt_path),
        ]
    )

    assert code == 0
    receipt = json.loads(receipt_path.read_text())
    assert receipt["body"]["verdict"] == "VERIFIED"
    assert "hmac_sha256" in receipt
    assert "VERIFIED" in capsys.readouterr().out


def test_verify_reads_the_agent_claim_and_fails_a_refuted_one(repo, tmp_path):
    project(repo)
    repo.write(
        "tests/test_calc.py",
        "from calc import add\n\ndef test_add():\n    assert add(2, 3) == -1\n",
    )
    repo.commit("green")
    claim = tmp_path / "proof.json"
    claim.write_text(json.dumps({"status": "success", "summary": "all tests pass"}))

    code = main(
        [
            "verify",
            "--repo",
            str(repo.path),
            "--base",
            "HEAD~1",
            "--head",
            "HEAD",
            "--claim",
            str(claim),
            "--out",
            str(tmp_path / "receipt.json"),
        ]
    )

    assert code == 1
    receipt = json.loads((tmp_path / "receipt.json").read_text())
    assert receipt["body"]["claim_check"] == "REFUTED"


def test_check_receipt_tells_valid_stale_and_tampered_apart(repo, tmp_path, monkeypatch):
    project(repo)
    repo.write("calc.py", "def add(a, b):\n    return a + b\n")
    repo.commit("fix")
    receipt_path = tmp_path / "receipt.json"
    monkeypatch.setenv("FACTORY_HMAC_KEY", "ci-secret")
    main(
        [
            "verify",
            "--repo",
            str(repo.path),
            "--base",
            "HEAD~1",
            "--head",
            "HEAD",
            "--out",
            str(receipt_path),
        ]
    )
    check = [
        "check-receipt",
        str(receipt_path),
        "--repo",
        str(repo.path),
        "--head",
        "HEAD",
        "--require-verified",
    ]

    assert main(check) == 0

    repo.write("calc.py", "def add(a, b):\n    return 5\n")
    repo.commit("later change")
    assert main(check) == 1

    receipt = json.loads(receipt_path.read_text())
    receipt["body"]["verdict"] = "VERIFIED"
    receipt["body"]["checks"] = []
    receipt_path.write_text(json.dumps(receipt))
    assert main(check) == 2


def test_review_refuses_a_receipt_that_does_not_match_the_code(repo, tmp_path, monkeypatch):
    project(repo)
    repo.write("calc.py", "def add(a, b):\n    return a + b\n")
    repo.commit("fix")
    receipt_path = tmp_path / "receipt.json"
    main(["verify", "--repo", str(repo.path), "--base", "HEAD~1", "--out", str(receipt_path)])
    receipt = json.loads(receipt_path.read_text())
    receipt["body"]["checks"] = []
    receipt_path.write_text(json.dumps(receipt))

    code = main(["review", str(receipt_path), "--repo", str(repo.path)])

    assert code == 3


def test_seal_signs_in_a_separate_step_without_running_any_code(repo, tmp_path, monkeypatch):
    project(repo)
    repo.write("calc.py", "def add(a, b):\n    return a + b\n")
    repo.commit("fix")
    receipt_path = tmp_path / "receipt.json"
    monkeypatch.delenv("FACTORY_HMAC_KEY", raising=False)
    main(["verify", "--repo", str(repo.path), "--base", "HEAD~1", "--out", str(receipt_path)])
    assert "hmac_sha256" not in json.loads(receipt_path.read_text())

    monkeypatch.setenv("FACTORY_HMAC_KEY", "ci-secret")
    assert main(["seal", str(receipt_path), "--repo", str(repo.path), "--head", "HEAD"]) == 0

    check = ["check-receipt", str(receipt_path), "--repo", str(repo.path), "--require-verified"]
    assert main(check) == 0


def test_seal_refuses_a_receipt_for_another_commit(repo, tmp_path, monkeypatch):
    project(repo)
    repo.write("calc.py", "def add(a, b):\n    return a + b\n")
    repo.commit("fix")
    receipt_path = tmp_path / "receipt.json"
    main(["verify", "--repo", str(repo.path), "--base", "HEAD~1", "--out", str(receipt_path)])
    repo.write("calc.py", "def add(a, b):\n    return 5\n")
    repo.commit("later")
    monkeypatch.setenv("FACTORY_HMAC_KEY", "ci-secret")

    assert main(["seal", str(receipt_path), "--repo", str(repo.path), "--head", "HEAD"]) == 1


def test_loop_exits_by_status_and_leaves_a_branch(repo, tmp_path, monkeypatch, capsys):
    from software_factory.author import AuthorReport

    project(repo)
    task = tmp_path / "task.md"
    task.write_text("Fix add")
    fixes = iter(["def add(a, b):\n    return 5 + 0 * a\n# done\n", None])

    class FakeClaude:
        provider = "anthropic"

        def __init__(self, commands, **options):
            assert commands == [PYTEST]
            assert options["model"] == "haiku"

        def __call__(self, prompt, workspace):
            if content := next(fixes):
                (workspace / "calc.py").write_text(content)
            return AuthorReport({"status": "success", "summary": "ok"}, 0.01)

    monkeypatch.setattr("software_factory.author.ClaudeAuthor", FakeClaude)
    arguments = ["loop", "--repo", str(repo.path), "--task", str(task), "--model", "haiku"]

    assert main([*arguments, "--branch", "factory/ok", "--out", str(tmp_path / "a")]) == 0
    assert "DELIVERED" in capsys.readouterr().out
    assert "done" in repo.git("show", "factory/ok:calc.py")
    assert main([*arguments, "--branch", "factory/ko", "--out", str(tmp_path / "b")]) == 1


def test_triage_exits_by_whether_a_human_is_needed(repo, tmp_path, capsys):
    project(repo)
    repo.write("calc.py", "def add(a, b):\n    return a + b\n")
    repo.write(
        "tests/test_more.py", "from calc import add\n\ndef test_b():\n    assert add(1, 1) == 2\n"
    )
    repo.commit("fix")
    receipt_path, review_path = tmp_path / "receipt.json", tmp_path / "review.json"
    main(["verify", "--repo", str(repo.path), "--base", "HEAD~1", "--out", str(receipt_path)])
    receipt = json.loads(receipt_path.read_text())
    review = {"decision": "APPROVED", "receipt_id": receipt["id"], "warnings": []}
    review_path.write_text(json.dumps(review))
    command = ["triage", str(receipt_path), "--repo", str(repo.path)]
    capsys.readouterr()

    assert main(command) == 1
    assert "task-not-judged" in capsys.readouterr().out
    out = tmp_path / "triage.json"
    assert main([*command, "--review", str(review_path), "--out", str(out)]) == 0
    assert json.loads(out.read_text()) == {"human_required": False, "reasons": []}

    receipt["body"]["risk"] = {"level": "low", "reasons": []}
    receipt["body"]["verdict"] = "FAILED"
    receipt_path.write_text(json.dumps(receipt))
    assert main([*command, "--review", str(review_path)]) == 3


def test_verify_prints_what_the_mutants_say_about_the_tests(repo, tmp_path, capsys):
    project(repo)
    repo.write(
        "calc.py", "def add(a, b):\n    return a + b\n\n\ndef unused(a):\n    return a * 2\n"
    )
    repo.commit("fix")
    command = ["verify", "--repo", str(repo.path), "--base", "HEAD~1", "--mutants", "9"]
    command += ["--out", str(tmp_path / "receipt.json")]

    assert main(command) == 0
    printed = capsys.readouterr().out
    assert "2/5 mutants repérés" in printed
    assert "changement défait: repéré" in printed
    assert "survit  calc.py:6  `*` → `//`" in printed

    repo.write("notes.md", "doc\n")
    repo.commit("doc")
    assert main(command) == 0
    assert "mutation: nothing-to-break" in capsys.readouterr().out


def test_verify_can_judge_a_history_without_factory_toml(repo, tmp_path):
    repo.write("calc.py", "def add(a, b):\n    return a - b\n")
    repo.write(
        "tests/test_calc.py", "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n"
    )
    repo.write(
        "conftest.py",
        "import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(__file__).parent))\n",
    )
    repo.commit("base")
    repo.write("calc.py", "def add(a, b):\n    return a + b\n")
    repo.commit("fix")
    config = tmp_path / "factory.toml"
    config.write_text(f'[tests]\ncommand = "{PYTEST}"\n')
    out = tmp_path / "receipt.json"

    code = main(
        [
            "verify",
            "--repo",
            str(repo.path),
            "--base",
            "HEAD~1",
            "--config",
            str(config),
            "--out",
            str(out),
        ]
    )

    assert code == 0
    assert json.loads(out.read_text())["body"]["config"]["source"].startswith("fichier ")


def test_review_refuses_a_reviewer_of_the_author_provider_or_without_its_key(
    repo, tmp_path, monkeypatch, capsys
):
    project(repo)
    repo.write("calc.py", "def add(a, b):\n    return a + b\n")
    repo.commit("fix")
    receipt_path = tmp_path / "receipt.json"
    main(["verify", "--repo", str(repo.path), "--base", "HEAD~1", "--out", str(receipt_path)])
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    review = ["review", str(receipt_path), "--repo", str(repo.path)]
    capsys.readouterr()

    assert main([*review, "--author", "codex", "--reviewer", "openai"]) == 4
    assert "même fournisseur" in capsys.readouterr().out
    assert main([*review, "--author", "claude-code", "--reviewer", "openai"]) == 4
    assert "OPENAI_API_KEY" in capsys.readouterr().out


def test_a_reviewer_that_breaks_is_a_clean_error(repo, tmp_path, monkeypatch, capsys):
    import software_factory.agents as agents

    def broken(model):
        def call(prompt, schema):
            raise RuntimeError("429 no credits")

        call.provider = "google"
        return call

    project(repo)
    repo.write("calc.py", "def add(a, b):\n    return a + b\n")
    repo.commit("fix")
    receipt_path = tmp_path / "receipt.json"
    main(["verify", "--repo", str(repo.path), "--base", "HEAD~1", "--out", str(receipt_path)])
    monkeypatch.setenv("GOOGLE_API_KEY", "k")
    monkeypatch.setitem(agents.MAKERS, "gemini", broken)
    capsys.readouterr()

    assert (
        main(["review", str(receipt_path), "--repo", str(repo.path), "--reviewer", "gemini"]) == 5
    )
    assert "relecteur en panne : RuntimeError: 429 no credits" in capsys.readouterr().out


def test_init_asks_who_writes_and_who_reviews(tmp_path, monkeypatch, capsys):
    answers = iter(["2", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr("software_factory.agents.available_clis", lambda: {"claude": True})
    monkeypatch.setenv("GOOGLE_API_KEY", "k")
    (tmp_path / "factory.toml").write_text('[tests]\ncommand = "pytest"\n')

    assert main(["init", "--repo", str(tmp_path)]) == 0

    written = (tmp_path / "factory.toml").read_text()
    assert written.startswith('[tests]\ncommand = "pytest"\n')
    assert '[agents]\nauthor = "codex"\nreviewer = "claude"\n' in written
    assert "Claude (claude -p)" in capsys.readouterr().out
    assert main(["init", "--repo", str(tmp_path)]) == 1


def test_init_creates_factory_toml_with_the_test_command(tmp_path, monkeypatch):
    answers = iter(["uv run pytest", "1", "2"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr("software_factory.agents.available_clis", lambda: {})
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    assert main(["init", "--repo", str(tmp_path)]) == 0

    from software_factory.config import load_config_file

    config = load_config_file(tmp_path / "factory.toml")
    assert (config.test_command, config.author, config.reviewer) == (
        "uv run pytest",
        "claude-code",
        "openai",
    )
