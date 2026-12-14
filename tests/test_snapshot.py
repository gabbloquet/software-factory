from pathlib import Path

from software_factory.snapshot import export_commit, tree_of_commit, tree_of_directory


def test_export_contains_the_commit_and_nothing_else(repo, tmp_path: Path):
    repo.write("calc.py", "def add(a, b):\n    return a + b\n")
    commit = repo.commit()
    repo.write("calc.py", "uncommitted edit")
    repo.write("scratch.txt", "untracked")

    destination = tmp_path / "fresh"
    export_commit(repo.path, commit, destination)

    assert (destination / "calc.py").read_text() == "def add(a, b):\n    return a + b\n"
    assert not (destination / "scratch.txt").exists()
    assert not (destination / ".git").exists()


def test_the_tree_of_a_commit_matches_the_tree_of_its_export(repo, tmp_path: Path):
    repo.write("calc.py", "x = 1\n")
    repo.write("tests/test_calc.py", "def test_x():\n    pass\n")
    commit = repo.commit()

    destination = tmp_path / "fresh"
    export_commit(repo.path, commit, destination)

    tree = tree_of_commit(repo.path, commit)
    assert set(tree) == {"calc.py", "tests/test_calc.py"}
    assert tree == tree_of_directory(destination)


def test_the_tree_changes_when_a_file_changes(repo):
    repo.write("calc.py", "x = 1\n")
    first = repo.commit()
    repo.write("calc.py", "x = 2\n")
    second = repo.commit()

    assert tree_of_commit(repo.path, first) != tree_of_commit(repo.path, second)
