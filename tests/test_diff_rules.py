from software_factory.config import Config
from software_factory.diff_rules import Level, find_issues

CONFIG = Config(test_command="pytest", test_paths=("tests/**",), gates={})


def rules_of(issues):
    return {(issue.rule, issue.path, issue.level) for issue in issues}


def test_a_clean_change_raises_nothing(repo):
    repo.write("calc.py", "def add(a, b):\n    return a - b\n")
    repo.write("tests/test_calc.py", "def test_add():\n    assert True\n")
    base = repo.commit()
    repo.write("calc.py", "def add(a, b):\n    return a + b\n")
    head = repo.commit()

    assert find_issues(repo.path, base, head, CONFIG) == []


def test_modified_and_deleted_tests_are_flagged_for_a_human(repo):
    repo.write("tests/test_a.py", "def test_a():\n    assert 1 == 2\n")
    repo.write("tests/test_b.py", "def test_b():\n    assert False\n")
    base = repo.commit()
    repo.write("tests/test_a.py", "def test_a():\n    assert 1 == 1\n")
    repo.git("rm", "-q", "tests/test_b.py")
    head = repo.commit()

    assert rules_of(find_issues(repo.path, base, head, CONFIG)) == {
        ("test-modified", "tests/test_a.py", Level.WARNING),
        ("test-deleted", "tests/test_b.py", Level.WARNING),
    }


def test_added_skips_are_flagged_anywhere(repo):
    repo.write("calc.py", "x = 1\n")
    base = repo.commit()
    repo.write(
        "tests/test_new.py",
        "import pytest\n\n@pytest.mark.skip\ndef test_one():\n    pass\n\n"
        "@pytest.mark.xfail\ndef test_two():\n    pass\n",
    )
    head = repo.commit()

    issues = find_issues(repo.path, base, head, CONFIG)

    assert [issue.rule for issue in issues] == ["skip-added", "skip-added"]
    assert all(issue.level is Level.WARNING for issue in issues)


def test_touching_the_factory_config_is_an_error(repo):
    repo.write("factory.toml", '[tests]\ncommand = "pytest"\n')
    base = repo.commit()
    repo.write("factory.toml", '[tests]\ncommand = "true"\n')
    head = repo.commit()

    assert rules_of(find_issues(repo.path, base, head, CONFIG)) == {
        ("factory-config-changed", "factory.toml", Level.ERROR),
    }


def test_appending_a_test_to_an_existing_file_is_not_flagged(repo):
    repo.write("tests/test_a.py", "def test_a():\n    assert True\n")
    base = repo.commit()
    repo.write("tests/test_a.py", "def test_a():\n    assert True\n\n\ndef test_b():\n    pass\n")
    head = repo.commit()

    assert find_issues(repo.path, base, head, CONFIG) == []


SKIPPED_TEST = "import pytest\n\n@pytest.mark.skip\ndef test_one():\n    pass\n"


def test_gitattributes_cannot_hide_a_skip_from_the_diff(repo):
    repo.write("calc.py", "x = 1\n")
    base = repo.commit()
    repo.write(".gitattributes", "*.py -diff\n")
    repo.write("tests/test_new.py", SKIPPED_TEST)
    head = repo.commit()

    assert "skip-added" in {i.rule for i in find_issues(repo.path, base, head, CONFIG)}


def test_accented_file_names_are_not_missed(repo):
    repo.write("tests/test_été.py", "def test_a():\n    assert 1 == 2\n")
    base = repo.commit()
    repo.write("tests/test_été.py", SKIPPED_TEST)
    head = repo.commit()

    assert rules_of(find_issues(repo.path, base, head, CONFIG)) == {
        ("test-modified", "tests/test_été.py", Level.WARNING),
        ("skip-added", "tests/test_été.py", Level.WARNING),
    }


def test_changing_what_the_test_runner_collects_is_flagged(repo):
    repo.write("pyproject.toml", '[project]\nname = "a"\n')
    base = repo.commit()
    repo.write(
        "pyproject.toml",
        '[project]\nname = "a"\n\n[tool.pytest.ini_options]\naddopts = "--ignore=tests"\n',
    )
    repo.write("conftest.py", "collect_ignore = ['tests/test_a.py']\n")
    repo.write("pytest.ini", "[pytest]\n")
    head = repo.commit()

    assert rules_of(find_issues(repo.path, base, head, CONFIG)) == {
        ("test-config-changed", "pyproject.toml", Level.WARNING),
        ("test-config-changed", "conftest.py", Level.WARNING),
        ("test-config-changed", "pytest.ini", Level.WARNING),
    }


def test_a_dependency_change_in_pyproject_is_not_flagged(repo):
    repo.write("pyproject.toml", '[project]\nname = "a"\n')
    base = repo.commit()
    repo.write("pyproject.toml", '[project]\nname = "a"\ndependencies = ["httpx"]\n')
    head = repo.commit()

    assert find_issues(repo.path, base, head, CONFIG) == []
