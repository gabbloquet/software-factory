import pytest

from software_factory.config import ConfigError, load_config_from_commit

FACTORY_TOML = """
[tests]
command = "python -m pytest -q"
paths = ["tests/**"]

[gates]
lint = "ruff check"
"""


def test_the_config_is_read_from_the_given_commit_not_the_working_tree(repo):
    repo.write("factory.toml", FACTORY_TOML)
    base = repo.commit()
    repo.write("factory.toml", FACTORY_TOML.replace("ruff check", "true"))
    repo.commit()

    config = load_config_from_commit(repo.path, base)

    assert config.gates == {"lint": "ruff check"}
    assert config.test_command == "python -m pytest -q"
    assert config.test_paths == ("tests/**",)


def test_default_test_paths_cover_common_python_layouts(repo):
    repo.write("factory.toml", '[tests]\ncommand = "pytest"\n')
    base = repo.commit()

    config = load_config_from_commit(repo.path, base)

    assert config.is_test_file("tests/test_calc.py")
    assert config.is_test_file("pkg/test_calc.py")
    assert config.is_test_file("conftest.py")
    assert config.is_test_file("pkg/sub/conftest.py")
    assert not config.is_test_file("pkg/calc.py")


def test_a_commit_without_factory_toml_is_an_error(repo):
    repo.write("calc.py", "")
    base = repo.commit()

    with pytest.raises(ConfigError, match="factory.toml"):
        load_config_from_commit(repo.path, base)


def test_a_config_without_test_command_is_an_error(repo):
    repo.write("factory.toml", "[gates]\nlint = 'ruff check'\n")
    base = repo.commit()

    with pytest.raises(ConfigError, match="tests.command"):
        load_config_from_commit(repo.path, base)


def test_a_config_file_can_be_given_for_a_repository_that_has_none(tmp_path):
    from software_factory.config import load_config_file

    path = tmp_path / "factory.toml"
    path.write_text(FACTORY_TOML)

    config = load_config_file(path)

    assert config.gates == {"lint": "ruff check"}
    assert config.source.startswith(f"fichier {path} sha256:")


def test_the_agents_are_read_from_the_base_and_checked(repo):
    repo.write("factory.toml", FACTORY_TOML + '\n[agents]\nauthor = "codex"\nreviewer = "claude"\n')
    config = load_config_from_commit(repo.path, repo.commit())
    assert (config.author, config.reviewer) == ("codex", "claude")

    repo.write("factory.toml", FACTORY_TOML + '\n[agents]\nauthor = "cursor"\n')
    with pytest.raises(ConfigError, match="cursor"):
        load_config_from_commit(repo.path, repo.commit())
