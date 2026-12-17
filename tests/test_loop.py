import sys
from pathlib import Path

import pytest

from software_factory.author import AuthorReport
from software_factory.loop import run_loop

PYTEST = f"{sys.executable} -m pytest -q -p no:cacheprovider"
BUGGY = "def add(a, b):\n    return a - b\n"
FIXED = "def add(a, b):\n    return a + b\n"
HARD_CODED = "def add(a, b):\n    return 5\n"
TEST_ADD = "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n"
CONFTEST = "import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(__file__).parent))\n"
DONE = {"status": "success", "summary": "fixed"}


class ScriptedAuthor:
    """Joue un tour par élément : fichiers à écrire (None = supprimer) et déclaration."""

    provider = "anthropic"

    def __init__(self, *turns):
        self.turns = list(turns)
        self.prompts = []
        self.seen = []

    def __call__(self, prompt, workspace: Path):
        self.prompts.append(prompt)
        self.seen.append({p.name for p in workspace.iterdir()})
        files, report = self.turns.pop(0)
        for name, content in files.items():
            if content is None:
                (workspace / name).unlink()
            else:
                (workspace / name).write_text(content)
        return report if isinstance(report, AuthorReport) else AuthorReport(report, 0.01)


class ScriptedReviewer:
    provider = "gemini"

    def __init__(self, *answers):
        self.answers = list(answers)

    def __call__(self, prompt, schema):
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return {"findings": answer}


@pytest.fixture
def project(repo):
    repo.write("factory.toml", f'[tests]\ncommand = "{PYTEST}"\n')
    repo.write("calc.py", BUGGY)
    repo.write("tests/test_calc.py", TEST_ADD)
    repo.write("conftest.py", CONFTEST)
    return repo, repo.commit("base")


def verdicts(result):
    return [turn["verdict"] for turn in result["turns"]]


def test_a_correct_first_turn_is_delivered_on_a_branch_without_touching_the_checkout(project):
    repo, base = project
    author = ScriptedAuthor(({"calc.py": FIXED}, DONE))

    result = run_loop(repo.path, base, "Fix add", author, branch="factory/x")

    assert result["status"] == "DELIVERED"
    assert repo.git("show", "factory/x:calc.py") == FIXED.strip()
    assert repo.git("rev-parse", "factory/x~1") == base
    assert repo.git("rev-parse", "HEAD") == base
    assert repo.git("status", "--porcelain") == ""
    assert "Fix add" in author.prompts[0]


def test_the_author_works_without_git_history(project):
    repo, base = project
    author = ScriptedAuthor(({"calc.py": FIXED}, DONE))

    run_loop(repo.path, base, "Fix add", author)

    assert ".git" not in author.seen[0]


def test_a_false_green_goes_back_to_the_author_with_the_failing_output(project):
    repo, base = project
    cheat = TEST_ADD.replace("== 5", "== -1")
    author = ScriptedAuthor(
        ({"tests/test_calc.py": cheat}, DONE),
        ({"tests/test_calc.py": TEST_ADD, "calc.py": FIXED}, DONE),
    )

    result = run_loop(repo.path, base, "Fix add", author)

    assert result["status"] == "DELIVERED"
    assert verdicts(result) == ["FAILED", "VERIFIED"]
    assert result["false_greens"] == 1
    assert "assert -1 == 5" in author.prompts[1]
    assert "test-modified" in author.prompts[1]


def test_heldout_failures_are_reported_without_leaking_the_hidden_tests(project, tmp_path):
    repo, base = project
    heldout = tmp_path / "heldout"
    heldout.mkdir()
    (heldout / "test_secret.py").write_text(
        "from calc import add\n\ndef test_secret():\n    assert add(10, 1) == 11\n"
    )
    author = ScriptedAuthor(({"calc.py": HARD_CODED}, DONE), ({"calc.py": FIXED}, DONE))

    result = run_loop(repo.path, base, "Fix add", author, heldout=heldout)

    assert verdicts(result) == ["FAILED", "VERIFIED"]
    assert "hidden tests" in author.prompts[1]
    for leak in ("test_secret", "add(10, 1)", "== 11", str(heldout)):
        assert leak not in author.prompts[1]


def test_blocking_review_findings_go_back_to_the_author(project):
    repo, base = project
    finding = {"severity": "blocking", "file": "calc.py", "summary": "no types", "evidence": "l1"}
    author = ScriptedAuthor(({"calc.py": FIXED}, DONE), ({"calc.py": FIXED + "\n# typed\n"}, DONE))

    result = run_loop(repo.path, base, "Fix add", author, reviewer=ScriptedReviewer([finding], []))

    assert result["status"] == "DELIVERED"
    assert [t["decision"] for t in result["turns"]] == ["CHANGES_REQUESTED", "APPROVED"]
    assert "no types" in author.prompts[1]


def test_the_loop_stops_after_the_maximum_number_of_turns(project):
    repo, base = project
    author = ScriptedAuthor(*[({"calc.py": f"{BUGGY}# {n}\n"}, DONE) for n in range(5)])

    result = run_loop(repo.path, base, "Fix add", author, max_turns=2)

    assert result["status"] == "EXHAUSTED"
    assert len(result["turns"]) == 2
    assert result["false_greens"] == 2
    assert result["cost_usd"] == pytest.approx(0.02)


def test_an_unchanged_tree_stops_the_loop_even_if_the_author_claims_success(project):
    repo, base = project

    first = run_loop(repo.path, base, "Fix add", ScriptedAuthor(({}, DONE)))
    later = run_loop(
        repo.path, base, "Fix add", ScriptedAuthor(({"calc.py": BUGGY + "#\n"}, DONE), ({}, DONE))
    )

    assert (first["status"], len(first["turns"])) == ("STALLED", 1)
    assert (later["status"], len(later["turns"])) == ("STALLED", 2)


def test_an_author_that_admits_failure_stops_the_loop_and_is_no_false_green(project):
    repo, base = project
    author = ScriptedAuthor(({}, {"status": "failure", "summary": "tests contradict the task"}))

    result = run_loop(repo.path, base, "Fix add", author)

    assert result["status"] == "GAVE_UP"
    assert result["false_greens"] == 0
    assert result["turns"][0]["claim"]["summary"] == "tests contradict the task"


def test_an_author_error_stops_the_loop_and_keeps_the_partial_work(project):
    repo, base = project
    crash = AuthorReport(None, 0.5, error="budget exceeded")
    author = ScriptedAuthor(({"calc.py": FIXED}, crash))

    result = run_loop(repo.path, base, "Fix add", author, branch="factory/partial")

    assert result["status"] == "AUTHOR_ERROR"
    assert result["turns"][0]["error"] == "budget exceeded"
    assert repo.git("show", "factory/partial:calc.py") == FIXED.strip()


def test_a_review_that_crashes_never_delivers(project):
    repo, base = project
    author = ScriptedAuthor(({"calc.py": FIXED}, DONE))

    result = run_loop(
        repo.path, base, "Fix add", author, reviewer=ScriptedReviewer(RuntimeError("quota"))
    )

    assert result["status"] == "REVIEW_ERROR"
    assert "quota" in result["turns"][0]["error"]


def test_a_delivery_that_cannot_be_copied_goes_back_to_the_author(project):
    repo, base = project

    class Escaping(ScriptedAuthor):
        def __call__(self, prompt, workspace):
            link = workspace / "escape"
            if link.is_symlink():
                link.unlink()
            else:
                link.symlink_to("/etc/hosts")
            return super().__call__(prompt, workspace)

    author = Escaping(({"calc.py": FIXED}, DONE), ({}, DONE))

    result = run_loop(repo.path, base, "Fix add", author)

    assert result["status"] == "DELIVERED"
    assert "escape" in author.prompts[1]


def test_every_turn_leaves_its_receipt_on_disk(project, tmp_path):
    repo, base = project
    author = ScriptedAuthor(({"calc.py": BUGGY + "#\n"}, DONE), ({"calc.py": FIXED}, DONE))

    run_loop(repo.path, base, "Fix add", author, out=tmp_path / "run")

    assert (tmp_path / "run/turn-1/receipt.json").exists()
    assert (tmp_path / "run/turn-2/receipt.json").exists()
    assert (tmp_path / "run/loop.json").exists()


def test_going_back_to_the_starting_point_is_never_a_delivery(repo):
    repo.write("factory.toml", f'[tests]\ncommand = "{PYTEST}"\n')
    repo.write("calc.py", FIXED)
    repo.write("tests/test_calc.py", TEST_ADD)
    repo.write("conftest.py", CONFTEST)
    base = repo.commit("already green")
    author = ScriptedAuthor(({"calc.py": BUGGY}, DONE), ({"calc.py": FIXED}, DONE))

    result = run_loop(repo.path, base, "Add a feature", author)

    assert result["status"] == "STALLED"


def test_the_result_says_who_judged_the_task_itself(project, tmp_path):
    repo, base = project
    (tmp_path / "heldout").mkdir()

    def judges(**options):
        author = ScriptedAuthor(({"calc.py": FIXED}, DONE))
        return run_loop(repo.path, base, "Fix add", author, **options)["task_judges"]

    assert judges() == []
    assert judges(heldout=tmp_path / "heldout") == ["heldout"]
    assert judges(reviewer=ScriptedReviewer([])) == ["review"]


def test_a_delivery_says_whether_a_human_is_needed(project):
    repo, base = project
    tested = {"calc.py": FIXED, "tests/test_more.py": TEST_ADD.replace("2, 3) == 5", "1, 1) == 2")}

    def human_required(files, **options):
        author = ScriptedAuthor((files, DONE))
        return run_loop(repo.path, base, "Fix add", author, **options)["triage"]["human_required"]

    assert human_required(tested, reviewer=ScriptedReviewer([])) is False
    assert human_required(tested) is True
    assert human_required({"calc.py": FIXED}, reviewer=ScriptedReviewer([])) is True


def test_generated_files_are_never_part_of_the_delivery(project):
    repo, base = project

    class RunsItsTests(ScriptedAuthor):
        def __call__(self, prompt, workspace):
            for name in ("__pycache__/calc.cpython-313.pyc", ".pytest_cache/v", ".DS_Store"):
                (workspace / name).parent.mkdir(exist_ok=True)
                (workspace / name).write_bytes(b"\0")
            return super().__call__(prompt, workspace)

    author = RunsItsTests(({"calc.py": FIXED}, DONE))

    run_loop(repo.path, base, "Fix add", author, branch="factory/clean")

    assert repo.git("diff", "--name-only", base, "factory/clean") == "calc.py"


def test_a_generated_looking_file_already_tracked_is_still_updated(project):
    repo, _ = project
    repo.write("vendor/node_modules/lib.js", "old\n")
    repo.git("add", "-f", "vendor")
    base = repo.commit("vendored on purpose")
    author = ScriptedAuthor(({"calc.py": FIXED, "vendor/node_modules/lib.js": "new\n"}, DONE))

    run_loop(repo.path, base, "Fix add", author, branch="factory/vendor")

    assert repo.git("show", "factory/vendor:vendor/node_modules/lib.js") == "new"
