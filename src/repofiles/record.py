"""The extra: a small file that says which rules a commit was checked against, and what came out.

It holds fingerprints and results. No names, no emails, no file contents."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from repofiles import __version__
from repofiles.check import Result
from repofiles.profile import Profile
from repofiles.repo import Repo, remote_key
from repofiles.schema import Mistake

SPACE = "repofiles"


def make(p: Profile, repo: Repo, results: list[Result]) -> dict[str, Any]:
    if not repo.head:
        raise Mistake("Commit something first. A record is about a commit")
    if repo.git("status", "--porcelain").strip():
        raise Mistake("There are changes that aren't committed, so the record wouldn't be true. Commit or stash them first")
    return {
        "repofiles_record": 1,
        "made_with": __version__,
        "at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repo": remote_key(repo.remote),
        "commit": repo.head,
        "tree": repo.git("rev-parse", "HEAD^{tree}").strip(),
        "profiles": p.names,
        "rules": p.fingerprint,
        "results": {r.name: r.state for r in results},
        "passed": all(r.state != "fail" for r in results),
    }


def write(path: Path, record: dict[str, Any]) -> None:
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", "utf-8")


def sign(path: Path, key: Path) -> Path:
    """With an SSH key you already have. The signature goes next to the record."""
    out = Path(f"{path}.sig")
    if out.exists():
        raise Mistake(f"{out} is already there")
    r = subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(key), "-n", SPACE, str(path)], capture_output=True, text=True)
    if r.returncode:
        raise Mistake("Couldn't sign: " + r.stderr.strip())
    return out


def verify(path: Path, repo: Repo | None, p: Profile | None, signers: Path | None, who: str | None) -> list[tuple[bool, str]]:
    try:
        d = json.loads(path.read_text("utf-8"))
        assert d["repofiles_record"] == 1
        commit, tree, rules, passed = d["commit"], d["tree"], d["rules"], d["passed"]
    except (OSError, ValueError, KeyError, AssertionError, TypeError):
        raise Mistake(f"{path} is not a repofiles record") from None
    out = [(bool(passed), "The checks passed" if passed else "The checks did not all pass")]
    if repo:
        there = repo.says("cat-file", "-e", f"{commit}^{{commit}}")
        real = repo.git("rev-parse", f"{commit}^{{tree}}").strip() if there else ""
        out.append(
            (there and real == tree, f"Commit {commit[:12]} is in this repo, with the same files" if there and real == tree else f"Commit {commit[:12]} isn't in this repo, or its files differ")
        )
    if p:
        out.append((p.fingerprint == rules, f"The rules are the same: {rules[:12]}" if p.fingerprint == rules else f"The rules differ. It used {rules[:12]}, yours are {p.fingerprint[:12]}"))
    if signers:
        sig = Path(f"{path}.sig")
        if not sig.is_file() or not who:
            raise Mistake(f"To check who signed it, there must be a {sig.name}, and --who says whose signature to expect")
        r = subprocess.run(["ssh-keygen", "-Y", "verify", "-f", str(signers), "-I", who, "-n", SPACE, "-s", str(sig)], capture_output=True, input=path.read_bytes())
        out.append((r.returncode == 0, f"Signed by {who}" if r.returncode == 0 else f"Not signed by {who}"))
    return out
