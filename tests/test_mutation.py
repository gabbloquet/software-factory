import sys

import pytest

from software_factory.config import Config
from software_factory.mutation import python_mutants, run_mutation
from software_factory.verify import verify

PYTEST = f"{sys.executable} -m pytest -q -p no:cacheprovider"
CONFIG = Config(test_command=PYTEST)
CONFTEST = "import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(__file__).parent))\n"
BEFORE = "def total(prices):\n    return 0\n"
AFTER = (
    "def total(prices):\n    result = 0\n    for p in prices:\n"
    "        result += p\n    return result\n"
)
STRONG = "from cart import total\n\ndef test_total():\n    assert total([2, 3]) == 5\n"
CANNOT_FAIL = "from cart import total\n\ndef test_total():\n    assert total([0, 0]) is not None\n"


def describe(source, lines):
    return [description for _, description, _ in python_mutants(source, lines)]


def deliver(repo, before, after):
    for path, content in {"conftest.py": CONFTEST, **before}.items():
        repo.write(path, content)
    base = repo.commit("base")
    for path, content in after.items():
        repo.write(path, content)
    return base, repo.commit("head")


def test_each_kind_of_decision_is_broken_in_its_own_mutant():
    source = "def f(a, b):\n    if a < b and not a == 3:\n        return a + b\n    return True\n"

    assert sorted(describe(source, {1, 2, 3, 4})) == sorted(
        [
            "`and` → `or`",
            "`<` → `>=`",
            "`not …` → `…`",
            "`==` → `!=`",
            "`3` → `4`",
            "`return …` → `return None`",
            "`+` → `-`",
            "`return …` → `return None`",
            "`True` → `False`",
        ]
    )


def test_only_the_changed_lines_are_broken():
    source = "def f(a):\n    x = a + 1\n    return x * 2\n"

    assert {line for line, _, _ in python_mutants(source, {2})} == {2}


def test_a_mutant_is_valid_python_with_a_single_difference():
    source = "def f(a, b):\n    return a == b or a == -b\n"

    mutated = [code for _, description, code in python_mutants(source, {2}) if "==" in description]

    assert len(mutated) == 2
    for code in mutated:
        compile(code, "calc.py", "exec")
        assert (code.count("=="), code.count("!=")) == (1, 1)


def test_messages_annotations_and_unreadable_python_are_left_alone():
    assert describe('def f(a: "int") -> "str":\n    raise ValueError("bad")\n', {1, 2}) == []
    assert describe("def broken(:\n", {1}) == []


def test_good_tests_catch_every_mutant(repo):
    base, head = deliver(
        repo,
        {"cart.py": BEFORE, "tests/test_old.py": "def test_ok():\n    pass\n"},
        {"cart.py": AFTER, "tests/test_cart.py": STRONG},
    )

    result = run_mutation(repo.path, base, head, CONFIG, max_mutants=10)

    assert result["status"] == "measured"
    assert result["survivors"] == []
    assert result["killed"] == result["total"] >= 3
    assert result["undo_caught"] is True


def test_a_test_that_cannot_fail_lets_the_mutants_live(repo):
    base, head = deliver(
        repo,
        {"cart.py": BEFORE, "tests/test_old.py": "def test_ok():\n    pass\n"},
        {"cart.py": AFTER, "tests/test_cart.py": CANNOT_FAIL},
    )

    result = run_mutation(repo.path, base, head, CONFIG, max_mutants=10)

    assert result["undo_caught"] is False
    assert "cart.py" in {survivor["path"] for survivor in result["survivors"]}
    assert result["killed"] < result["total"]


def test_a_mutant_that_never_ends_is_caught_without_waiting_for_the_full_timeout(repo):
    loop = "def down(n):\n    while n > 0:\n        n = n - 1\n    return n\n"
    test = "from loop import down\n\ndef test_down():\n    assert down(3) == 0\n"
    base, head = deliver(repo, {"a.txt": "a\n"}, {"loop.py": loop, "tests/test_loop.py": test})

    result = run_mutation(repo.path, base, head, CONFIG, max_mutants=10)

    assert result["status"] == "measured"
    assert "`-` → `+`" not in {survivor["change"] for survivor in result["survivors"]}


def test_the_number_of_mutants_is_bounded_and_the_choice_is_stable(repo):
    code = "".join(f"def f{n}(a):\n    return a + {n}\n" for n in range(20))
    test = "import many\n\ndef test_one():\n    assert many.f1(1) == 2\n"
    base, head = deliver(repo, {"a.txt": "a\n"}, {"many.py": code, "tests/test_many.py": test})

    first = run_mutation(repo.path, base, head, CONFIG, max_mutants=4)
    second = run_mutation(repo.path, base, head, CONFIG, max_mutants=4)

    assert first["total"] == 4
    assert first["candidates"] == 60
    assert len({survivor["line"] for survivor in first["survivors"]}) > 1
    assert first == second


def test_a_new_file_has_nothing_to_undo_and_documentation_nothing_to_break(repo):
    base, head = deliver(repo, {"a.txt": "a\n"}, {"cart.py": AFTER, "tests/test_cart.py": STRONG})
    assert run_mutation(repo.path, base, head, CONFIG, max_mutants=2)["undo_caught"] is None

    repo.write("README.md", "doc\n")
    result = run_mutation(repo.path, head, repo.commit(), CONFIG, max_mutants=2)
    assert result == {"status": "nothing-to-break"}


def test_another_language_is_still_checked_by_undoing_the_change(repo):
    test = "def test_js():\n    assert 'fixed' in open('app.js').read()\n"
    base, head = deliver(repo, {"app.js": "bug\n"}, {"app.js": "fixed\n", "tests/test_js.py": test})

    result = run_mutation(repo.path, base, head, CONFIG, max_mutants=5)

    assert (result["undo_caught"], result["total"]) == (True, 0)


@pytest.mark.parametrize(
    ("test", "rule"), [(STRONG, None), (CANNOT_FAIL, "change-not-tested")], ids=["good", "weak"]
)
def test_verify_turns_weak_tests_into_a_reason_to_call_a_human(repo, test, rule):
    before = {
        "factory.toml": f'[tests]\ncommand = "{PYTEST}"\n',
        "cart.py": BEFORE,
        "tests/test_old.py": "def test_ok():\n    pass\n",
    }
    base, head = deliver(repo, before, {"cart.py": AFTER, "tests/test_cart.py": test})

    body = verify(repo.path, base, head, mutants=5)["body"]

    assert body["verdict"] == "VERIFIED"
    assert body["mutation"]["status"] == "measured"
    rules = {reason["rule"] for reason in body["risk"]["reasons"]}
    assert (rule in rules) if rule else (rules == set())
    assert body["risk"]["level"] == ("high" if rule else "low")


def test_mutation_is_off_by_default_and_skipped_when_the_delivery_fails(repo):
    before = {
        "factory.toml": f'[tests]\ncommand = "{PYTEST}"\n',
        "cart.py": BEFORE,
        "tests/test_cart.py": STRONG,
    }
    base, head = deliver(repo, before, {"cart.py": AFTER})
    assert verify(repo.path, base, head)["body"]["mutation"] is None

    repo.write("cart.py", BEFORE + "# still wrong\n")
    assert verify(repo.path, base, repo.commit(), mutants=5)["body"]["mutation"] is None
