import os
from pathlib import Path

import pytest

from software_factory.snapshot import (
    SnapshotError,
    export_commit,
    tree_of_commit,
    tree_of_directory,
)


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


def test_gitattributes_cannot_hide_a_file_from_the_tree_nor_from_the_copy(repo, tmp_path: Path):
    repo.write(".gitattributes", "calc.py export-ignore\n")
    repo.write("calc.py", "x = 666\n")
    commit = repo.commit()

    export_commit(repo.path, commit, tmp_path / "fresh")

    assert "calc.py" in tree_of_commit(repo.path, commit)
    assert (tmp_path / "fresh" / "calc.py").read_text() == "x = 666\n"


def test_executable_files_and_inner_symlinks_survive_the_export(repo, tmp_path: Path):
    repo.write("run.sh", "#!/bin/sh\n")
    (repo.path / "run.sh").chmod(0o755)
    (repo.path / "link.sh").symlink_to("run.sh")
    commit = repo.commit()

    export_commit(repo.path, commit, tmp_path / "fresh")

    assert os.access(tmp_path / "fresh" / "run.sh", os.X_OK)
    assert os.readlink(tmp_path / "fresh" / "link.sh") == "run.sh"
    assert tree_of_commit(repo.path, commit) == tree_of_directory(tmp_path / "fresh")


def test_a_symlink_leaving_the_copy_is_refused(repo, tmp_path: Path):
    (repo.path / "escape").symlink_to("../../outside")
    commit = repo.commit()

    with pytest.raises(SnapshotError, match="escape"):
        export_commit(repo.path, commit, tmp_path / "fresh")
