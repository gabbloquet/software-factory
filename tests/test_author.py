import json
import sys
from pathlib import Path

import pytest

from software_factory.author import ClaudeAuthor

FAKE = """#!{python}
import json, os, sys
prompt = sys.stdin.read()
seen = {{"args": sys.argv[1:], "prompt": prompt, "env": sorted(os.environ), "cwd": os.getcwd()}}
open({record!r}, "w").write(json.dumps(seen))
{body}
"""


@pytest.fixture
def fake_claude(tmp_path: Path):
    record = tmp_path / "seen.json"

    def install(body: str) -> tuple[str, Path]:
        executable = tmp_path / "claude"
        executable.write_text(FAKE.format(python=sys.executable, record=str(record), body=body))
        executable.chmod(0o755)
        return str(executable), record

    return install


def answer(**fields) -> str:
    return f"print({json.dumps(json.dumps(fields))})"


def test_the_claim_and_the_cost_come_from_the_structured_output(fake_claude, tmp_path):
    claim = {"status": "success", "summary": "ok"}
    executable, record = fake_claude(
        answer(is_error=False, structured_output=claim, total_cost_usd=0.12)
    )
    author = ClaudeAuthor(["pytest -q"], model="haiku", executable=executable)

    report = author("do it", tmp_path)

    assert (report.claim, report.cost_usd, report.error) == (claim, 0.12, None)
    seen = json.loads(record.read_text())
    assert seen["prompt"] == "do it"
    assert Path(seen["cwd"]) == tmp_path.resolve()
    assert "--model=haiku" in seen["args"]
    assert "Bash(pytest -q)" in seen["args"]


def test_the_author_never_sees_the_signing_key_nor_the_reviewer_key(
    fake_claude, tmp_path, monkeypatch
):
    for name in ("FACTORY_HMAC_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.setenv(name, "secret")
    executable, record = fake_claude(answer(is_error=False, structured_output=None))

    ClaudeAuthor([], executable=executable)("do it", tmp_path)

    seen = json.loads(record.read_text())["env"]
    assert not {"FACTORY_HMAC_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY"} & set(seen)


def test_an_error_answer_is_reported_with_its_cost(fake_claude, tmp_path):
    executable, _ = fake_claude(
        answer(is_error=True, subtype="error_max_budget_usd", total_cost_usd=1.0) + "\nsys.exit(1)"
    )

    report = ClaudeAuthor([], executable=executable)("do it", tmp_path)

    assert report.claim is None
    assert report.cost_usd == 1.0
    assert report.error == "error_max_budget_usd"


def test_an_unreadable_answer_or_a_missing_cli_is_an_error(fake_claude, tmp_path):
    executable, _ = fake_claude("print('Not logged in')\nsys.exit(1)")

    assert "Not logged in" in ClaudeAuthor([], executable=executable)("x", tmp_path).error
    assert "introuvable" in ClaudeAuthor([], executable="no-such-cli")("x", tmp_path).error


CODEX = """#!{python}
import json, os, sys
args = sys.argv[1:]
seen = {{"args": args, "env": sorted(os.environ), "cwd": os.getcwd()}}
open({record!r}, "w").write(json.dumps(seen))
out = args[args.index("--output-last-message") + 1]
schema = json.load(open(args[args.index("--output-schema") + 1]))
{body}
"""


def fake_codex(tmp_path, body):
    record = tmp_path / "seen.json"
    executable = tmp_path / "codex"
    executable.write_text(CODEX.format(python=sys.executable, record=str(record), body=body))
    executable.chmod(0o755)
    return str(executable), record


def test_codex_writes_in_the_workspace_sandbox_and_its_last_message_is_the_claim(tmp_path):
    from software_factory.author import CodexAuthor

    claim = {"status": "success", "summary": "ok"}
    executable, record = fake_codex(
        tmp_path, f"open(out, 'w').write({json.dumps(json.dumps(claim))})"
    )
    workspace = tmp_path / "work"
    workspace.mkdir()

    report = CodexAuthor(model="gpt-6.3", executable=executable)("do it", workspace)

    assert (report.claim, report.error) == (claim, None)
    seen = json.loads(record.read_text())
    assert Path(seen["cwd"]) == workspace.resolve()
    assert seen["args"][:2] == ["exec", "--sandbox"] and seen["args"][2] == "workspace-write"
    assert "--skip-git-repo-check" in seen["args"] and "--model" in seen["args"]
    assert seen["args"][-1] == "do it"
    assert not any(arg.startswith("--dangerously") for arg in seen["args"])


def test_codex_without_a_final_message_or_missing_is_an_error(tmp_path, monkeypatch):
    from software_factory.author import CodexAuthor

    monkeypatch.setenv("FACTORY_HMAC_KEY", "secret")
    executable, record = fake_codex(tmp_path, "sys.exit(1)")

    report = CodexAuthor(executable=executable)("do it", tmp_path)

    assert report.claim is None and "code 1" in report.error
    assert "FACTORY_HMAC_KEY" not in json.loads(record.read_text())["env"]
    assert "introuvable" in CodexAuthor(executable="no-such-codex")("x", tmp_path).error


def test_an_unset_model_keeps_the_author_default():
    from software_factory.author import make_author

    assert make_author("claude-code", [], model=None).model == "sonnet"
    assert make_author("codex", [], model=None, max_budget_usd=1.0).model is None
