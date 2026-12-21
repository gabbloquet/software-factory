"""Lecture d'un diff unifié : quelles lignes une PR ajoute, numérotées dans le fichier après."""

import re

HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def added_lines(diff: str) -> dict[str, set[int]]:
    """Chaque fichier touché et ses lignes ajoutées ou modifiées (aucune s'il est supprimé).

    Les lignes d'un hunk sont comptées d'après son en-tête : une ligne supprimée qui commence
    par `-- ` (un commentaire SQL) s'écrit `--- ` et n'est pas prise pour un en-tête de fichier.
    """
    files: dict[str, set[int]] = {}
    old_path: str | None = None
    current: set[int] | None = None
    line = old_left = new_left = 0
    for text in diff.splitlines():
        if old_left > 0 or new_left > 0:
            if text.startswith("\\"):
                continue
            if text.startswith("+"):
                current.add(line)
                line += 1
                new_left -= 1
            elif text.startswith("-"):
                old_left -= 1
            else:  # ligne de contexte
                line += 1
                old_left -= 1
                new_left -= 1
        elif text.startswith("--- "):
            old_path = text[4:].removeprefix("a/")
            current = None
        elif text.startswith("+++ "):
            new_path = text[4:]
            path = old_path if new_path == "/dev/null" else new_path.removeprefix("b/")
            current = files.setdefault(path, set())
        elif (hunk := HUNK.match(text)) and current is not None:
            old_count, start, new_count = hunk.groups()
            old_left = 1 if old_count is None else int(old_count)
            new_left = 1 if new_count is None else int(new_count)
            line = int(start)
    return files
