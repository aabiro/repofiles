"""File writes that respect the owner, including private modes and local edits."""

from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path

from repofiles.schema import Mistake


def ordinary(path: Path) -> bool:
    """True for a regular file with one name. False only if absent."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise Mistake(f"{path} is a link, a shared file or a special file. Left it alone")
    if hasattr(os, "getuid") and info.st_uid != os.getuid():
        raise Mistake(f"{path} belongs to another user. Left it alone")
    return True


def local(root: Path, name: str) -> Path:
    """Never redirect a write through an existing directory link."""
    part = Path(name)
    if part.is_absolute() or part.drive or not part.parts or ".." in part.parts or any(s.casefold() == ".git" for s in part.parts):
        raise Mistake(f"{name} isn't a safe place to write")
    path = root / part
    if path.parent.resolve() != root.resolve() / part.parent or path.is_symlink():
        raise Mistake(f"{name} isn't a safe place to write through a link")
    ordinary(path)
    return path


def snapshot(path: Path) -> tuple[bytes, int] | None:
    if ordinary(path):
        return path.read_bytes(), stat.S_IMODE(path.stat().st_mode)
    return None


def write(path: Path, data: bytes, mode: int = 0o600, *, exclusive: bool = False) -> None:
    """Do not truncate the existing file if writing the replacement fails."""
    prior = snapshot(path)
    if prior is not None:
        if exclusive:
            raise Mistake(f"{path} already exists. Choose another file")
        if not (prior[1] & 0o222) or not os.access(path, os.W_OK):
            raise Mistake(f"{path} is read-only. Left it alone")
        mode = prior[1] & 0o777
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".repofiles-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            temporary.chmod(mode)
            if snapshot(path) != prior:
                raise Mistake(f"{path} changed while writing. Left it alone")
            if prior is None and os.name != "nt":
                os.link(temporary, path)
            elif prior is None:
                temporary.rename(path)
            else:
                temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
