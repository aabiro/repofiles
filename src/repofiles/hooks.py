"""What runs when you commit and push."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from repofiles import arbiter, passkey, safeio
from repofiles.check import as_text, commands, commit_faults, matches, message_faults, run_command, secrets_in
from repofiles.profile import Profile
from repofiles.repo import Repo, remote_key
from repofiles.schema import Mistake

HOOKS = ("commit-msg", "pre-commit", "pre-push")
MARK = "# Written by repofiles."
NONE = re.compile(r"0+\Z")


def script(hook: str, guarded: bool = False) -> str:
    py = sys.executable.replace("'", "'\\''")
    if guarded:
        return f"""#!/bin/sh
{MARK} Protected Git hook. A missing installation or assignment must stop Git.
exec '{py}' -I -m repofiles hook --require-arbiter {hook} "$@"
"""
    return f"""#!/bin/sh
{MARK} Change it in your profile, not here.
if [ -x '{py}' ] && '{py}' -c 'import repofiles' 2>/dev/null; then
  exec '{py}' -m repofiles hook {hook} "$@"
elif command -v repofiles >/dev/null 2>&1; then
  exec repofiles hook {hook} "$@"
fi
echo "repofiles isn't installed here, so nothing was checked." >&2
"""


def installation(repo: Repo, guarded: bool = False) -> list[str]:
    """Explain when Git will not use the expected local hooks."""
    other = repo.git("config", "--get", "core.hooksPath", ok=(0, 1)).strip()
    if other:
        return [f"Git uses core.hooksPath = {other}. Check its integration by hand"]
    problems = []
    for name in HOOKS:
        path = safeio.local(repo.common, f"hooks/{name}")
        if not path.is_file():
            problems.append(f"{name} is missing")
        elif path.read_bytes() != script(name, guarded).encode():
            problems.append(f"{name} differs from the generated hook")
        elif not os.access(path, os.X_OK):
            problems.append(f"{name} is not executable")
    return problems


def commit_msg(p: Profile, repo: Repo, file: str) -> list[str]:
    text = Path(file).read_text("utf-8", "replace")
    return message_faults(p, text.split("# ------------------------ >8 ------------------------")[0])


def pre_commit(p: Profile, repo: Repo) -> list[str]:
    """Looks at what is about to be committed, which can differ from the file on disk."""
    out = []
    staged = [f for f in repo.git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").split("\0") if f]
    for f in staged:
        if any(matches(f, n) for n in p.get("files.forbidden", [])):
            out.append(f"{f} shouldn't be committed")
        size = repo.git("cat-file", "-s", f":{f}", ok=(0, 128)).strip()
        if not size:
            continue  # a submodule
        if p.get("files.max_mb") and int(size) > p.get("files.max_mb") * 1_000_000:
            out.append(f"{f} is over {p.get('files.max_mb')} MB")
            continue
        text = as_text(repo.raw("cat-file", "blob", f":{f}"))
        if text is None:
            continue
        if p.get("secrets.scan"):
            out += [f"{f}:{n} looks like {what}" for n, what in secrets_in(text, p.get("secrets.allow", []))]
        if re.search(r"(?m)^<{7} ", text) and re.search(r"(?m)^>{7} ", text):
            out.append(f"{f} has a merge left half done")
    email = p.get("commits.email")
    if email and not re.search(email, repo.git("config", "user.email", ok=(0, 1)).strip()):
        out.append("Your email here isn't one this repo allows. Set it with: git config user.email")
    return out


def pre_push(p: Profile, repo: Repo, lines: str) -> list[str]:
    out: list[str] = []
    guarded = p.get("branches.protected", [])
    for line in lines.splitlines():
        _, new, ref, old = line.split()
        gone, fresh = bool(NONE.match(new)), bool(NONE.match(old))
        if ref.startswith("refs/tags/"):
            tag, want = ref.removeprefix("refs/tags/"), p.get("releases.tag")
            if want and not gone and re.match(r"v?\d", tag) and not re.search(want, tag):
                out.append(f"The tag {tag} doesn't look like {want}")
            continue
        branch = ref.removeprefix("refs/heads/")
        if any(matches(branch, g) for g in guarded):
            if gone:
                out.append(f"{branch} is protected, so it can't be deleted")
                continue
            if not fresh and not repo.says("merge-base", "--is-ancestor", old, new) and not p.get("branches.force_push", False):
                out.append(f"This would rewrite {branch}. Pull first, or push to a new branch")
            elif not fresh and not p.get("branches.direct_push", True):
                out.append(f"{branch} is protected. Push a branch and open a pull request")
        elif not gone and p.get("branches.name") and not re.search(p.get("branches.name"), branch):
            out.append(f"The branch {branch} doesn't look like {p.get('branches.name')}")
        if gone:
            continue
        known = ["--not", "--remotes"] if fresh or not repo.says("cat-file", "-e", old) else [f"^{old}"]
        for sha in repo.git("rev-list", "--no-merges", "--max-count=200", new, *known).split():
            out += [f"{sha[:7]}: {fault}" for fault in commit_faults(p, repo, sha)]
    return list(dict.fromkeys(out))


def hook(p: Profile, repo: Repo, name: str, args: list[str], stdin: str = "") -> list[str]:
    if name == "commit-msg":
        return commit_msg(p, repo, args[0])
    out = pre_commit(p, repo) if name == "pre-commit" else pre_push(p, repo, stdin)
    if not out and p.get("arbiter"):

        def details() -> dict:
            info: dict = {"checks": commands(p, name)}
            if name == "pre-push":
                if len(args) != 2 or not stdin.strip():
                    raise Mistake("Verified pushes need the remote and the exact reference updates")
                destination = remote_key(args[1])
                if "://" in args[1] and not destination:
                    raise Mistake("Cannot verify the push destination")
                info.update(destination=destination or args[1], url_sha256=passkey.fingerprint(args[1].encode()), changes=stdin.splitlines())
            else:
                staged = repo.git("diff", "--cached", "--no-ext-diff", "--no-textconv", "--raw", "--no-abbrev", "--no-renames")
                info.update(staged=staged.splitlines())
            return info

        arbiter.approve(p, repo, "Push Git references" if name == "pre-push" else "Prepare a commit", details)
    if not out:
        out = [f"{r.name}: {r.said}" for n, c in commands(p, name).items() if (r := run_command(repo, n, c)).state == "fail"]
    return out
