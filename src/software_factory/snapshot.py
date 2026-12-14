"""Copie neuve d'un commit, et empreinte de son arbre de fichiers.

La copie part de `git archive` : seul ce qui est commité y entre, sans `.git`, sans fichier
non suivi, sans cache ni modification en cours. C'est le « contexte neuf » où la preuve
est rejouée.
"""

import hashlib
import io
import os
import subprocess
import tarfile
from pathlib import Path


def _archive(repository: Path, commit: str) -> tarfile.TarFile:
    raw = subprocess.run(
        ["git", "archive", "--format=tar", commit],
        cwd=repository,
        check=True,
        capture_output=True,
    ).stdout
    return tarfile.open(fileobj=io.BytesIO(raw))


def export_commit(repository: Path, commit: str, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with _archive(repository, commit) as archive:
        archive.extractall(destination, filter="data")


def _hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def tree_of_commit(repository: Path, commit: str) -> dict[str, str]:
    tree: dict[str, str] = {}
    with _archive(repository, commit) as archive:
        for member in archive.getmembers():
            if member.isfile():
                extracted = archive.extractfile(member)
                assert extracted is not None
                tree[member.name] = _hash(extracted.read())
            elif member.issym():
                tree[member.name] = _hash(b"link:" + member.linkname.encode())
    return tree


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
