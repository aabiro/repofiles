"""The extra: a small file that says which rules a commit was checked against, and what came out.

It holds fingerprints and results. No names, no emails, no file contents."""

from __future__ import annotations

import json
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from repofiles import __version__, safeio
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
    safeio.write(path, (json.dumps(record, indent=2, sort_keys=True) + "\n").encode(), exclusive=True)


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate key")
    return fields


def _read(path: Path) -> tuple[bytes, dict[str, Any]]:
    """Validate one snapshot. Signing and verification use these exact bytes."""
    try:
        raw = path.read_bytes()
        d = json.loads(raw, object_pairs_hook=_unique)
        if type(d["repofiles_record"]) is not int or d["repofiles_record"] != 1 or type(d["passed"]) is not bool:
            raise ValueError
        if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", d["commit"]):
            raise ValueError
        if len(d["tree"]) != len(d["commit"]) or not re.fullmatch(r"[0-9a-f]+", d["tree"]) or not re.fullmatch(r"[0-9a-f]{64}", d["rules"]):
            raise ValueError
        results = d["results"]
        if not isinstance(results, dict) or not results or any(not k or v not in ("ok", "skip", "fail") for k, v in results.items()):
            raise ValueError
        if d["passed"] != ("fail" not in results.values()):
            raise Mistake("The record contradicts its own check results. Run the checks again")
        return raw, d
    except (OSError, ValueError, KeyError, TypeError):
        raise Mistake(f"{path} is not a valid repofiles record") from None


def sign(path: Path, key: Path) -> Path:
    """With an SSH key you already have. The signature goes next to the record."""
    out = Path(f"{path}.sig")
    if out.exists() or out.is_symlink():
        raise Mistake(f"{out} is already there")
    raw, _ = _read(path)
    r = subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(key), "-n", SPACE], capture_output=True, input=raw)
    if r.returncode:
        raise Mistake("Couldn't sign: " + r.stderr.decode("utf-8", "replace").strip())
    safeio.write(out, r.stdout, exclusive=True)
    return out


def verify(path: Path, repo: Repo | None, p: Profile | None, signers: Path | None, who: str | None) -> list[tuple[bool, str]]:
    if (who is not None or signers is not None) and not (who and signers):
        raise Mistake("Checking a signature requires both --who and --signers")
    raw, d = _read(path)
    commit, tree, rules, passed = d["commit"], d["tree"], d["rules"], d["passed"]
    out = [(passed, "The record reports no failed checks" if passed else "The record reports failed checks")]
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
        r = subprocess.run(["ssh-keygen", "-Y", "verify", "-f", str(signers), "-I", who, "-n", SPACE, "-s", str(sig)], capture_output=True, input=raw)
        out.append((r.returncode == 0, f"Signed by {who}" if r.returncode == 0 else f"Not signed by {who}"))
    return out
