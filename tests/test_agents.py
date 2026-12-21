import json
import sys

import pytest

from software_factory.agents import (
    AgentError,
    ClaudeReviewer,
    choose_reviewer,
    load_agents,
)

CLAUDE_KEY_FREE = {"claude": True, "codex": False}
ALL = {"GOOGLE_API_KEY": "k", "OPENAI_API_KEY": "k"}


def chosen(author, requested=None, env=ALL, clis=CLAUDE_KEY_FREE, **options):
    return choose_reviewer(author, requested, env=env, clis=clis, **options).name


def test_the_reviewer_comes_from_another_provider_than_the_author():
    assert chosen("claude-code") == "gemini"
    assert chosen("codex") == "claude"


def test_without_an_explicit_choice_the_first_available_reviewer_is_taken():
    assert chosen("claude-code", env={"OPENAI_API_KEY": "k"}) == "openai"
    assert chosen("codex", clis={"claude": False}, env={"GEMINI_API_KEY": "k"}) == "gemini"


def test_an_explicit_reviewer_of_another_provider_is_kept():
    assert chosen("claude-code", "openai") == "openai"
    assert chosen("codex", "gemini") == "gemini"


def test_a_reviewer_of_the_same_provider_is_refused_unless_allowed():
    with pytest.raises(AgentError, match="même fournisseur"):
        chosen("claude-code", "claude")
    with pytest.raises(AgentError, match="même fournisseur"):
        chosen("codex", "openai")

    assert chosen("claude-code", "claude", allow_same_provider=True) == "claude"


def test_a_missing_key_or_cli_is_said_plainly():
    with pytest.raises(AgentError, match="OPENAI_API_KEY"):
        chosen("claude-code", "openai", env={})
    with pytest.raises(AgentError, match="aucun relecteur"):
        chosen("codex", env={}, clis={"claude": False})


def test_unknown_names_are_errors():
    with pytest.raises(AgentError, match="cursor"):
        chosen("cursor")
    with pytest.raises(AgentError, match="mistral"):
        chosen("claude-code", "mistral")


def test_the_agents_section_is_optional_and_checked(tmp_path):
    assert load_agents({}) == {"author": "claude-code", "reviewer": None}
    assert load_agents({"agents": {"author": "codex", "reviewer": "gemini"}}) == {
        "author": "codex",
        "reviewer": "gemini",
    }
    with pytest.raises(AgentError, match="agents"):
        load_agents({"agents": {"author": "codex", "typo": 1}})
    with pytest.raises(AgentError, match="cursor"):
        load_agents({"agents": {"author": "cursor"}})


def test_the_claude_reviewer_runs_claude_without_tools_and_reads_the_structured_output(tmp_path):
    record = tmp_path / "seen.json"
    fake = tmp_path / "claude"
    fake.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        "seen = {'args': sys.argv[1:], 'stdin': sys.stdin.read()}\n"
        f"json.dump(seen, open({str(record)!r}, 'w'))\n"
        "print(json.dumps({'is_error': False, 'structured_output': {'findings': []}}))\n"
    )
    fake.chmod(0o755)

    answer = ClaudeReviewer(model="opus", executable=str(fake))("relis ceci", {"type": "object"})

    assert answer == {"findings": []}
    seen = json.loads(record.read_text())
    assert seen["stdin"] == "relis ceci"
    assert "--tools=" in seen["args"] and "--model=opus" in seen["args"]


def test_every_proposed_reviewer_is_of_another_provider():
    from software_factory.agents import AUTHORS, REVIEWERS

    for author in AUTHORS.values():
        assert {REVIEWERS[name].provider for name in author.reviewers} - {author.provider}
        assert all(REVIEWERS[name].provider != author.provider for name in author.reviewers)


def test_providers_are_companies():
    from software_factory.agents import AUTHORS, REVIEWERS

    assert {a.provider for a in AUTHORS.values()} == {"anthropic", "openai"}
    assert {r.provider for r in REVIEWERS.values()} == {"anthropic", "openai", "google"}
