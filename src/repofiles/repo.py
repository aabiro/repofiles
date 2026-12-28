"""The little we need from Git."""

from __future__ import annotations

import fnmatch
import re
import subprocess
from pathlib import Path

from repofiles import profile
from repofiles.schema import Mistake


class NoProfile(Mistake):
    """The repository has no assignment. An invalid assignment is a different error."""


class Repo:
    def __init__(self, path: Path | str = "."):
        r = subprocess.run(["git", "-C", str(path), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
        if r.returncode:
            raise Mistake(f"{Path(path).resolve()} is not in a Git repo")
        self.root = Path(r.stdout.strip())

    def git(self, *args: str, ok: tuple[int, ...] = (0,), data: str | None = None) -> str:
        r = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True, input=data, errors="replace")
        if r.returncode not in ok:
            raise Mistake(f"git {args[0]}: {r.stderr.strip() or 'failed'}")
        return r.stdout

    def raw(self, *args: str) -> bytes:
        return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True).stdout

    def says(self, *args: str) -> bool:
        return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True).returncode == 0

    @property
    def common(self) -> Path:
        return (self.root / self.git("rev-parse", "--git-common-dir").strip()).resolve()

    @property
    def head(self) -> str:
        return self.git("rev-parse", "--verify", "-q", "HEAD", ok=(0, 1)).strip()

    @property
    def branch(self) -> str:
        return self.git("symbolic-ref", "--short", "-q", "HEAD", ok=(0, 1)).strip()

    @property
    def remote(self) -> str:
        return self.git("config", "--get", "remote.origin.url", ok=(0, 1)).strip()

    @property
    def key(self) -> str:
        """github.com/owner/name, whichever way it was cloned. The folder, if there is no remote."""
        return remote_key(self.remote) or self.root.as_posix()

    def files(self) -> list[str]:
        return [f for f in self.git("ls-files", "-z").split("\0") if f]

    def names(self) -> list[str]:
        """The profiles this repo uses. An exact entry beats a pattern such as github.com/me/*."""
        book = profile.repos()
        for key in (self.key, self.root.as_posix()):
            if key in book:
                return book[key]
        for pattern in sorted((k for k in book if "*" in k), key=len, reverse=True):
            if fnmatch.fnmatchcase(self.key, pattern):
                return book[pattern]
        raise NoProfile(f"No profile chosen for {self.key}. Try: repofiles use base")


def remote_key(url: str) -> str:
    m = re.match(r"(?:[a-z+]+://)?(?:[^@/]+@)?([A-Za-z0-9.-]+\.[A-Za-z]+)(?::\d+)?[:/](.+?)(?:\.git)?/?$", url)
    return f"{m[1].lower()}/{m[2]}" if m else ""
