"""Close ~/.repofiles so a program, or an AI agent, can't change your rules by accident."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

from repofiles.schema import Mistake

MAC = sys.platform == "darwin"
WINDOWS = sys.platform == "win32"
NOT_HERE = "`lock` doesn't work on Windows. Nothing was changed"


def _all(root: Path) -> list[Path]:
    inside = [p for p in root.rglob("*") if ".git" not in p.relative_to(root).parts and not p.is_symlink()]
    if any(p.is_file() and p.stat().st_nlink != 1 for p in inside):
        raise Mistake("A file has more than one name. Refusing to change permissions on shared files")
    return sorted(inside, key=lambda p: -len(p.parts)) + [root]


def _tool(args: list[str], paths: list[Path], sudo: bool) -> None:
    for i in range(0, len(paths), 500):
        try:
            r = subprocess.run((["sudo"] if sudo else []) + args + [str(p) for p in paths[i : i + 500]], capture_output=not sudo, text=True)
        except FileNotFoundError:
            raise Mistake(f"{args[0]} isn't on this computer") from None
        if r.returncode:
            raise Mistake(f"{args[0]} failed" + (f": {r.stderr.strip()}" if r.stderr else ""))


def lock(root: Path, hard: bool = False) -> None:
    if WINDOWS:
        raise Mistake(NOT_HERE)
    paths = _all(root)
    if hard:
        _tool(["chflags", "schg"] if MAC else ["chattr", "+i"], paths, True)
    elif MAC:
        _tool(["chflags", "uchg"], paths, False)
    else:
        for p in paths:
            p.chmod(p.stat().st_mode & ~0o222)


def unlock(root: Path, hard: bool = False) -> None:
    if WINDOWS:
        raise Mistake(NOT_HERE)
    paths = _all(root)[::-1]
    if hard:
        _tool(["chflags", "noschg"] if MAC else ["chattr", "-i"], paths, True)
    elif MAC:
        _tool(["chflags", "nouchg"], paths, False)
    else:
        for p in paths:
            p.chmod(p.stat().st_mode | 0o200)


def is_locked(root: Path) -> bool:
    """Inspect the directory only. A write test could replace a user's file."""
    info = root.stat()
    if MAC and info.st_flags & (stat.UF_IMMUTABLE | stat.SF_IMMUTABLE):
        return True
    return (not WINDOWS and not (info.st_mode & 0o222)) or not os.access(root, os.W_OK)
