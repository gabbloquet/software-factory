"""Tester les tests : casser le code livré, et regarder si un test échoue.

Un test incapable d'échouer ne protège rien, et la couverture ne le voit pas. On casse
donc ce que la livraison a changé, de deux façons :
- défaire tout le changement : au moins un test doit échouer (tous les langages) ;
- casser une décision à la fois sur les lignes changées (Python) : une comparaison, une
  opération, une constante, un retour.

Un mutant qui survit n'est pas toujours un défaut : certains ne changent rien au
comportement. Le résultat est un score à lire, pas un verdict.
"""

import ast
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from software_factory.config import Config
from software_factory.execution import fresh_copy, run_command
from software_factory.git import added_line_numbers, changed_lines
from software_factory.risk import DOCUMENTATION, matches
from software_factory.snapshot import restore_files

# Sans .pyc, un mutant de même taille écrit dans la même seconde n'est pas masqué par le cache.
NO_BYTECODE = {"PYTHONDONTWRITEBYTECODE": "1"}

COMPARISONS: dict[type[ast.cmpop], tuple[str, type[ast.cmpop], str]] = {
    ast.Eq: ("==", ast.NotEq, "!="),
    ast.NotEq: ("!=", ast.Eq, "=="),
    ast.Lt: ("<", ast.GtE, ">="),
    ast.GtE: (">=", ast.Lt, "<"),
    ast.Gt: (">", ast.LtE, "<="),
    ast.LtE: ("<=", ast.Gt, ">"),
    ast.In: ("in", ast.NotIn, "not in"),
    ast.NotIn: ("not in", ast.In, "in"),
    ast.Is: ("is", ast.IsNot, "is not"),
    ast.IsNot: ("is not", ast.Is, "is"),
}
OPERATIONS: dict[type[ast.operator], tuple[str, type[ast.operator], str]] = {
    ast.Add: ("+", ast.Sub, "-"),
    ast.Sub: ("-", ast.Add, "+"),
    ast.Mult: ("*", ast.FloorDiv, "//"),
    ast.Div: ("/", ast.Mult, "*"),
    ast.FloorDiv: ("//", ast.Mult, "*"),
}


def _break(node: ast.AST) -> str | None:
    """Casse le nœud sur place et décrit le changement ; None si rien à y casser."""
    match node:
        case ast.Compare(ops=[operator, *rest]) if type(operator) in COMPARISONS:
            before, replacement, after = COMPARISONS[type(operator)]
            node.ops = [replacement(), *rest]
        case ast.BoolOp(op=ast.And()):
            before, after, node.op = "and", "or", ast.Or()
        case ast.BoolOp(op=ast.Or()):
            before, after, node.op = "or", "and", ast.And()
        case ast.BinOp(op=operator) | ast.AugAssign(op=operator) if type(operator) in OPERATIONS:
            before, replacement, after = OPERATIONS[type(operator)]
            node.op = replacement()
        case ast.Constant(value=bool(value)):
            before, after, node.value = str(value), str(not value), not value
        case ast.Constant(value=int(value)):
            before, after, node.value = str(value), str(value + 1), value + 1
        case ast.Return(value=ast.expr() as value) if not (
            isinstance(value, ast.Constant) and value.value is None
        ):
            before, after, node.value = "return …", "return None", ast.Constant(None)
        case ast.UnaryOp(op=ast.Not(), operand=operand):
            before, after = "not …", "…"
            node.operand = ast.UnaryOp(ast.Not(), operand)
        case _:
            return None
    return f"`{before}` → `{after}`"


def _annotations(tree: ast.AST) -> set[int]:
    """Positions, dans le parcours, des nœuds d'annotation : les casser ne change rien."""
    inside: set[int] = set()
    for node in ast.walk(tree):
        for name in ("annotation", "returns"):
            annotation = getattr(node, name, None)
            if isinstance(annotation, ast.AST):
                inside.update(id(inner) for inner in ast.walk(annotation))
    return {position for position, node in enumerate(ast.walk(tree)) if id(node) in inside}


def python_mutants(source: str, lines: set[int]) -> Iterator[tuple[int, str, str]]:
    """Ligne, description et code de chaque mutant, sur les seules lignes données."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return
    ignored = _annotations(tree)
    for position, node in enumerate(ast.walk(tree)):
        line = getattr(node, "lineno", None)
        if line not in lines or position in ignored:
            continue
        mutated = ast.parse(source)
        target = next(n for i, n in enumerate(ast.walk(mutated)) if i == position)
        if description := _break(target):
            yield line, description, ast.unparse(mutated)


def _spread(items: list, maximum: int) -> list:
    """Au plus `maximum` éléments, répartis sur toute la liste, toujours les mêmes."""
    if len(items) <= maximum:
        return items
    return [items[index * len(items) // maximum] for index in range(maximum)]


def run_mutation(
    repository: Path, base: str, head: str, config: Config, max_mutants: int
) -> dict[str, Any]:
    changed = {
        path: lines
        for path, lines in changed_lines(repository, base, head).items()
        if not config.is_test_file(path) and not matches(path, DOCUMENTATION)
    }
    new_lines = added_line_numbers(repository, base, head)

    with fresh_copy(repository, head) as copy:
        sources = {
            path: (copy / path).read_text(encoding="utf-8", errors="replace")
            for path in changed
            if path.endswith(".py") and new_lines.get(path) and (copy / path).is_file()
        }
        candidates = [
            (path, *mutant)
            for path, source in sources.items()
            for mutant in python_mutants(source, new_lines[path])
        ]
        with fresh_copy(repository, base) as before:
            can_undo = any((before / path).is_file() for path in changed)
        if not candidates and not can_undo:
            return {"status": "nothing-to-break"}

        # Référence : mêmes fichiers, réécrits par `ast` mais non cassés.
        for path in {candidate[0] for candidate in candidates}:
            (copy / path).write_text(ast.unparse(ast.parse(sources[path])))
        started = time.monotonic()
        reference = run_command(
            "reference", config.test_command, copy, config.timeout_seconds, NO_BYTECODE
        )
        if reference["outcome"] != "pass":
            return {"status": "not-measurable", "detail": reference["output"][-500:]}
        timeout = min(config.timeout_seconds, 3 * (time.monotonic() - started) + 5)

        def caught() -> bool:
            outcome = run_command("mutant", config.test_command, copy, timeout, NO_BYTECODE)
            return outcome["outcome"] != "pass"

        survivors = []
        chosen = _spread(candidates, max_mutants)
        for path, line, change, code in chosen:
            (copy / path).write_text(code)
            if not caught():
                survivors.append({"path": path, "line": line, "change": change})
            (copy / path).write_text(sources[path])

        undo_caught = None
        if can_undo:
            for path in changed:
                (copy / path).unlink(missing_ok=True)
            restore_files(repository, base, copy, wanted=lambda path: path in changed)
            undo_caught = caught()

    return {
        "status": "measured",
        "undo_caught": undo_caught,
        "candidates": len(candidates),
        "total": len(chosen),
        "killed": len(chosen) - len(survivors),
        "survivors": survivors,
    }
