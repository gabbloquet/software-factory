"""Copie neuve d'un commit, et empreinte de son arbre de fichiers.

La copie est écrite depuis les objets git : seul ce qui est commité y entre, sans `.git`,
sans fichier non suivi, sans cache ni modification en cours. C'est le « contexte neuf »
où la preuve est rejouée. `git archive` ne convient pas : il obéit au `.gitattributes`
livré, et `export-ignore` y cacherait un fichier à la fois à la copie et au reçu.
"""

import hashlib
import os
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path

from software_factory.git import git_bytes

SYMLINK = "120000"
SUBMODULE = "160000"
EXECUTABLE = "100755"


class SnapshotError(Exception):
    pass


def _entries(repository: Path, commit: str) -> Iterator[tuple[str, str, bytes]]:
    """Mode, chemin et contenu de chaque fichier du commit."""
    listing = git_bytes(repository, "ls-tree", "-r", "-z", "--full-tree", commit)
    entries = []
    for line in listing.split(b"\0"):
        if line:
            meta, path = line.split(b"\t", 1)
            mode, _, sha = meta.decode().split(" ")
            entries.append((mode, os.fsdecode(path), sha))

    blobs = [sha for mode, _, sha in entries if mode != SUBMODULE]
    stream = git_bytes(repository, "cat-file", "--batch", stdin="\n".join(blobs).encode())
    position = 0
    for mode, path, sha in entries:
        if mode == SUBMODULE:
            yield mode, path, sha.encode()
            continue
        header_end = stream.index(b"\n", position)
        size = int(stream[position:header_end].split(b" ")[2])
        start = header_end + 1
        yield mode, path, stream[start : start + size]
        position = start + size + 1


def _write_entry(root: Path, mode: str, relative: str, content: bytes) -> None:
    """Écrit une entrée sous `root`, sans jamais suivre un lien posé par le code livré."""
    target = root / relative
    current = root
    for part in Path(relative).parts[:-1]:
        current = current / part
        if current.is_symlink() or current.is_file():
            current.unlink()
        current.mkdir(exist_ok=True)
    if target.is_dir() and not target.is_symlink():
        shutil.rmtree(target)
    target.unlink(missing_ok=True)

    if mode == SUBMODULE:
        target.mkdir()
    elif mode == SYMLINK:
        pointed = os.path.normpath(target.parent / os.fsdecode(content))
        if not Path(pointed).is_relative_to(root):
            raise SnapshotError(f"lien symbolique hors du dépôt : {relative}")
        target.symlink_to(os.fsdecode(content))
    else:
        target.write_bytes(content)
        if mode == EXECUTABLE:
            target.chmod(0o755)


def restore_files(
    repository: Path, commit: str, destination: Path, wanted: Callable[[str], bool]
) -> list[str]:
    """Remet dans `destination` les fichiers voulus, tels qu'ils sont dans le commit."""
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    restored = []
    for mode, path, content in _entries(repository, commit):
        if wanted(path):
            _write_entry(root, mode, path, content)
            restored.append(path)
    return restored


def export_commit(repository: Path, commit: str, destination: Path) -> None:
    restore_files(repository, commit, destination, wanted=lambda _: True)


def _hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def tree_of_commit(repository: Path, commit: str) -> dict[str, str]:
    prefixes = {SYMLINK: b"link:", SUBMODULE: b"submodule:"}
    return {
        path: _hash(prefixes.get(mode, b"") + content)
        for mode, path, content in _entries(repository, commit)
    }


def tree_of_directory(root: Path) -> dict[str, str]:
    tree: dict[str, str] = {}
    for current, directories, files in os.walk(root):
        directories.sort()
        for name in files:
            path = Path(current) / name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink():
                tree[relative] = _hash(b"link:" + os.readlink(path).encode())
            else:
                tree[relative] = _hash(path.read_bytes())
    return tree
