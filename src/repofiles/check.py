"""Does this repo match its profile? Nothing here changes a file."""

from __future__ import annotations

import fnmatch
import functools
import os
import re
import shutil
import subprocess
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from repofiles import gateway, safeio
from repofiles.profile import Profile
from repofiles.repo import Repo


@dataclass(frozen=True)
class Result:
    name: str
    state: str  # ok, fail, skip
    said: str = ""
    fixable: bool = False  # `repofiles apply` puts it right


def matches(path: str, pattern: str) -> bool:
    """`*.pem` anywhere, `dist/` a whole folder, `docs/*.md` from the top."""
    pattern = pattern.removeprefix("/")
    if pattern.endswith("/"):
        return path.startswith(pattern) or f"/{pattern}" in f"/{path}"
    return fnmatch.fnmatchcase(path, pattern) or ("/" not in pattern and fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], pattern))


# Keys with a shape of their own. This finds common mistakes. It isn't a replacement for a full scanner.
SECRETS = [
    (name, re.compile(p))
    for name, p in (
        ("a private key", r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----"),
        ("an AWS key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
        ("a GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})"),
        ("a GitLab token", r"\bglpat-[A-Za-z0-9_-]{20,}"),
        ("a Slack token", r"\bxox[abeprs]-[A-Za-z0-9-]{10,}"),
        ("a Stripe key", r"\b[rs]k_live_[A-Za-z0-9]{16,}"),
        ("a Google key", r"\bAIza[A-Za-z0-9_-]{35}\b"),
        ("an Anthropic key", r"\bsk-ant-[A-Za-z0-9_-]{20,}"),
        ("an OpenAI key", r"\bsk-(?:proj|svcacct|admin)-[A-Za-z0-9_-]{20,}"),
        ("a Hugging Face token", r"\bhf_[A-Za-z0-9]{30,}"),
        ("an npm token", r"\bnpm_[A-Za-z0-9]{36}\b"),
        ("a PyPI token", r"\bpypi-[A-Za-z0-9_-]{50,}"),
        ("a password in a web address", r"\b[a-z][a-z0-9+.-]*://[^\s/:@'\"<>{}$]+:[^\s/@'\"<>{}$]{6,}@[\w.-]+"),
    )
]


# postgres://user:password@localhost is how every example is written. It isn't a leak.
EXAMPLE = re.compile(r"(?i)://[^/@]*:[^/@]*(?:pass(?:word|wd)?|secret|change[-_]?me|example|x{4,}|\*{3,}|your[-_])[^/@]*@|@(?:localhost|127\.0\.0\.1|(?:[\w-]+\.)*example\.(?:com|org|net|test))\b")
ALLOW = "repofiles:allow"


def secrets_in(text: str, allow: list[str]) -> Iterator[tuple[int, str]]:
    """(line, what it looks like). Never the secret itself. A line that says repofiles:allow is skipped."""
    ok = [re.compile(a) for a in allow]
    for n, line in enumerate(text.splitlines(), 1):
        if len(line) > 20_000 or ALLOW in line or any(a.search(line) for a in ok):
            continue
        for what, shape in SECRETS:
            if (hit := shape.search(line)) and not (what == "a password in a web address" and EXAMPLE.search(hit[0])):
                yield n, what
                break


def as_text(data: bytes) -> str | None:
    return None if b"\0" in data[:8000] else data.decode("utf-8", "replace")


CONVENTIONAL = re.compile(r"(?P<type>[A-Za-z]+)(?:\((?P<scope>[^()\r\n]+)\))?(?P<bang>!)?: (?P<rest>\S.*)\Z")


def message_faults(p: Profile, message: str) -> list[str]:
    """What is wrong with a commit message, in words that say how to fix it."""
    lines = [x for x in message.replace("\r\n", "\n").split("\n") if not x.startswith("#")]
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines:
        return ["The message is empty"]
    first, body, out = lines[0].rstrip(), "\n".join(lines[1:]).strip(), []
    if re.match(r"(Merge|Revert) |(fixup|squash|amend)! ", first):
        return []
    if p.get("commits.style") == "conventional":
        types, scopes = p.get("commits.types", []), p.get("commits.scopes", [])
        m = CONVENTIONAL.match(first)
        if not m:
            out.append(f'Start with a type, like "{(types or ["feat"])[0]}: add a login page"')
        else:
            if types and m["type"] not in types:
                out.append(f'"{m["type"]}" is not one of the types: {", ".join(types)}')
            if scopes and m["scope"] and m["scope"] not in scopes:
                out.append(f'"{m["scope"]}" is not one of the scopes: {", ".join(scopes)}')
    longest = p.get("commits.subject_max")
    if longest and len(first) > longest:
        out.append(f"The first line is {len(first)} characters. Keep it to {longest}")
    if p.get("commits.no_final_period") and first.endswith("."):
        out.append("Drop the full stop at the end of the first line")
    if len(lines) > 1 and lines[1].strip():
        out.append("Leave the second line empty")
    trailers = re.findall(r"(?m)^([A-Za-z][A-Za-z-]*): .+$", body)
    words = re.sub(r"(?m)^[A-Za-z][A-Za-z-]*: .+$", "", body).strip()
    if p.get("commits.body_required") and not words:
        out.append("Say why, under the first line")
    if p.get("commits.ticket") and not re.search(p.get("commits.ticket"), message):
        out.append(f"Mention a ticket that looks like {p.get('commits.ticket')}")
    if p.get("commits.signoff") and "Signed-off-by" not in trailers:
        out.append("Add a Signed-off-by line: git commit -s")
    out += [f'End with a "{t}:" line' for t in p.get("commits.trailers", []) if t not in trailers]
    out += [f"Take out what matches {f}" for f in p.get("commits.forbid", []) if re.search(f, message)]
    return out


def commit_faults(p: Profile, repo: Repo, sha: str) -> list[str]:
    out = message_faults(p, repo.git("log", "-1", "--format=%B", sha))
    email = p.get("commits.email")
    if email and not re.search(email, repo.git("log", "-1", "--format=%ae", sha).strip()):
        out.append("The author's email isn't one this repo allows")
    if p.get("commits.signed") and not _signed(repo, "commit", sha):
        out.append("It isn't signed")
    return out


def _signed(repo: Repo, kind: str, name: str) -> bool:
    """There is a signature. Whose it is takes a list of keys, which GitHub or `git verify-commit` has."""
    text = repo.git("cat-file", "-p", name)
    return bool(re.search(r"(?m)^gpgsig", text.split("\n\n")[0])) if kind == "commit" else "-----BEGIN " in text and " SIGNATURE-----" in text


def new_commits(p: Profile, repo: Repo) -> list[str]:
    """Commits that aren't on the main branch online yet. Old history is left alone, so a repo can start today."""
    if not repo.head:
        return []
    main = f"origin/{p.get('git.default_branch', 'main')}"
    if not repo.says("rev-parse", "--verify", "-q", main):
        return [repo.head]
    return repo.git("rev-list", "--max-count=200", "--no-merges", f"{main}..HEAD").split()


def _list(items: list[str], most: int = 5) -> str:
    return ", ".join(items[:most]) + (f" and {len(items) - most} more" if len(items) > most else "")


def will_add(p: Profile) -> set[str]:
    """Files `repofiles apply` puts in the repo."""
    return set(p.get("files.copy", {})) | ({"AGENTS.md"} if p.get("agents.write") else set()) | ({"CLAUDE.md"} if p.get("agents.claude") else set())


Rule = Callable[[Profile, Repo, list[str]], tuple | None]
RULES: list[tuple[str, Rule]] = []


def rule(name: str) -> Callable[[Rule], Rule]:
    def keep(f: Rule) -> Rule:
        RULES.append((name, f))
        return f

    return keep


def verdict(bad: list[str], what: str) -> tuple[str, str]:
    return ("fail", f"{what}: {_list(bad)}") if bad else ("ok", "")


def missing(p: Profile, gone: list[str], fixable: bool, what: str) -> tuple:
    return (*verdict(gone, what), bool(gone) and fixable and bool(p.folders))


def read(repo: Repo, path: str) -> str:
    file = repo.root / path
    return (as_text(file.read_bytes()) or "") if file.is_file() and not file.is_symlink() else ""


@rule("git.config")
def _config(p, repo, files):
    want = p.get("git.config")
    if not want or not p.folders:  # a build server has its own settings
        return None
    off = [f"{k} = {v}" for k, v in want.items() if repo.git("config", "--local", "--get", k, ok=(0, 1)).strip() != str(v)]
    return missing(p, off, True, "Not set in this repo")


@rule("git.default_branch")
def _default(p, repo, files):
    want = p.get("git.default_branch")
    now = repo.git("symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD", ok=(0, 1)).strip().removeprefix("origin/")
    if not want or not now:
        return None
    return ("ok", "") if now == want else ("fail", f"The main branch is {now}, not {want}")


@rule("branches.name")
def _branch(p, repo, files):
    want, now = p.get("branches.name"), repo.branch
    if not want or not now or now == p.get("git.default_branch", "main") or any(matches(now, b) for b in p.get("branches.protected", [])):
        return None
    return ("ok", "") if re.search(want, now) else ("fail", f"{now} doesn't look like {want}")


@rule("commits")
def _commits(p, repo, files):
    if not any(k.startswith("commits.") for k in p.settings):
        return None
    new = new_commits(p, repo)
    bad = [f"{sha[:7]} ({'; '.join(f)})" for sha in new if (f := commit_faults(p, repo, sha))]
    return verdict(bad, "New commits to fix") if new else ("skip", "No new commits")


@rule("files.required")
def _required(p, repo, files):
    have = {f.lower() for f in files}
    want = p.get("files.required")
    if not want:
        return None
    gone = [w for w in want if not any(o.lower() in have for o in w.split("|"))]
    return missing(p, [w.replace("|", " or ") for w in gone], all(set(w.split("|")) & will_add(p) for w in gone), "Missing")


@rule("files.forbidden")
def _forbidden(p, repo, files):
    no = p.get("files.forbidden")
    return verdict([f for f in files if any(matches(f, n) for n in no)], "Shouldn't be committed") if no else None


@rule("files.ignored")
def _ignored(p, repo, files):
    want = p.get("files.ignored")
    return verdict([w for w in want if not repo.says("check-ignore", "-q", "--no-index", w)], "Add to .gitignore") if want else None


@rule("files.max_mb")
def _size(p, repo, files):
    most = p.get("files.max_mb")
    if not most:
        return None
    big = [f for f in files if (repo.root / f).is_file() and (repo.root / f).stat().st_size > most * 1_000_000]
    return verdict(big, f"Over {most} MB")


@rule("files.line_endings")
def _endings(p, repo, files):
    if p.get("files.line_endings") != "lf":
        return None
    rows = repo.git("ls-files", "--eol").splitlines()
    return verdict([r.split("\t", 1)[1] for r in rows if re.match(r"i/(crlf|mixed)\s", r)], "Windows line endings")


@rule("files.final_newline")
def _newline(p, repo, files):
    if not p.get("files.final_newline"):
        return None
    bad = [f for f in files if (t := read(repo, f)) and not t.endswith("\n") and not f.endswith((".svg", ".min.js", ".min.css"))]
    return verdict(bad, "No new line at the end")


@rule("files.conflicts")
def _conflicts(p, repo, files):
    return verdict([f for f in files if re.search(r"(?m)^<{7} .*\n(?:.*\n)*?={7}\r?\n(?:.*\n)*?>{7} ", read(repo, f))], "A merge was left half done")


@rule("readme.sections")
def _readme(p, repo, files):
    want = p.get("readme.sections")
    if not want:
        return None
    name = next((f for f in files if f.lower() in ("readme.md", "readme.rst", "readme")), "")
    heads = {h.strip().lower() for h in re.findall(r"(?m)^#{1,6}\s+(.+?)\s*#*$", read(repo, name))}
    return verdict([w for w in want if not any(o.strip().lower() in heads for o in w.split("|"))], "README has no heading for")


@rule("secrets.scan")
def _secrets(p, repo, files):
    if not p.get("secrets.scan"):
        return None
    bad = [f"{f}:{n} looks like {what}" for f in files for n, what in secrets_in(read(repo, f), p.get("secrets.allow", []))]
    if not bad:
        return ("ok", "")
    return ("fail", f"{_list(bad)}. Take it out and change the key. Only an example? End the line with {ALLOW}")


@rule("agents.read_first")
def _pages(p, repo, files):
    want = p.get("agents.read_first")
    if not want:
        return None
    gone = [w for w in want if w not in files and not (repo.root / w).is_file()]
    return missing(p, gone, set(gone) <= will_add(p), "Pages agents are told to read, but missing")


@rule("agents.max_words")
def _words(p, repo, files):
    most = p.get("agents.max_words")
    n = len(read(repo, "AGENTS.md").split())
    return None if not most or not n else ("ok", "") if n <= most else ("fail", f"AGENTS.md is {n} words. Keep it to {most} and move the rest to pages")


@rule("agents.write")
def _block(p, repo, files):
    from repofiles.apply import END, START, agents_block

    if not p.get("agents.write") or not p.folders:
        return None
    text = read(repo, "AGENTS.md")
    if START not in text:
        return ("fail", "AGENTS.md doesn't have your rules yet", True)
    if text.count(START) != 1 or text.count(END) != 1 or text.index(END) < text.index(START):
        return ("fail", "AGENTS.md has ambiguous markers. Review it by hand")
    now = text[text.index(START) : text.index(END) + len(END)].replace("\r\n", "\n")
    return ("ok", "") if now == agents_block(p) else ("fail", "The rules in AGENTS.md are out of date", True)


def _inactive(title: str, on: bool | None, still: list[str]) -> tuple | None:
    if on is None:
        return ("fail", gateway.unmanaged(title, still)) if still else None
    return ("fail", gateway.off(title, still)) if still else ("ok", "")


@rule("agents.hooks.copilot")
def _copilot(p, repo, files):
    from repofiles.apply import copilot_files, copilot_left, hook_for
    from repofiles.schema import Mistake

    on = hook_for(p, "copilot").get("write")
    if not on:
        return _inactive("Copilot", on, copilot_left(repo.root))
    try:
        expected = copilot_files(p)
        for name in expected:
            safeio.local(repo.root, name)
    except Mistake as error:
        return ("fail", str(error))
    if not expected:
        return None
    bad = [name for name, text in expected.items() if name not in files or read(repo, name).replace("\r\n", "\n") != text]
    return verdict(bad, "Copilot hooks missing from Git or out of date")


def _gateway(p: Profile, repo: Repo, files: list[str], name: str) -> tuple | None:
    """One program's gateway. Switched on, its script and its entry are in Git and say what the profile says. Switched off,
    no part of it is in the repo. An installed hook needs an explicit choice."""
    from repofiles.apply import gateway_script, hook_for
    from repofiles.schema import Mistake

    program, on = gateway.PROGRAMS[name], hook_for(p, name).get("write")
    if not on:
        return _inactive(program.title, on, gateway.left(repo.root, name))
    script, file = program.script, program.file
    try:
        text = gateway_script(p, name)
        safeio.local(repo.root, script)
        safeio.local(repo.root, file)
    except Mistake as error:
        return ("fail", str(error))
    try:
        now = gateway.read(repo.root / file)
        settled = gateway.registered(now, name, bool(p.get("arbiter"))) == now
    except Mistake as why:
        return ("fail", f"{file} {why}. To switch the gateway on, put this in it yourself:\n{gateway.by_hand(name, bool(p.get('arbiter'))).rstrip()}")
    right = {script: read(repo, script).replace("\r\n", "\n") == text, file: settled}
    return verdict([f for f, good in right.items() if f not in files or not good], f"The {program.title} gateway is missing from Git or out of date")


for _name in gateway.PROGRAMS:
    rule(f"agents.hooks.{_name}")(functools.partial(_gateway, name=_name))


def workflows(files: list[str]) -> list[str]:
    return [f for f in files if re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", f)]


@rule("ci.workflows")
def _ci(p, repo, files):
    want = p.get("ci.workflows")
    gone = [w for w in want or [] if f".github/workflows/{w}" not in files]
    return missing(p, gone, {f".github/workflows/{w}" for w in gone} <= will_add(p), "No workflow called") if want else None


@rule("ci.pinned_actions")
def _pinned(p, repo, files):
    if not p.get("ci.pinned_actions"):
        return None
    bad = []
    for f in workflows(files):
        for use in re.findall(r"(?m)^\s*(?:-\s*)?uses:\s*['\"]?([^'\"\s#]+)", read(repo, f)):
            if not use.startswith("./") and not re.search(r"@(?:[0-9a-f]{40}|sha256:[0-9a-f]{64})\Z", use):
                bad.append(f"{use} in {Path(f).name}")
    return verdict(bad, "Pin to a full commit")


@rule("ci.permissions")
def _permissions(p, repo, files):
    if not p.get("ci.permissions"):
        return None
    bad = [Path(f).name for f in workflows(files) if not re.search(r"(?m)^permissions:", read(repo, f)) or re.search(r"(?m)^\s*permissions:\s*write-all", read(repo, f))]
    return verdict(bad, "Add `permissions:` at the top, with only what it needs")


@rule("ci.timeouts")
def _timeouts(p, repo, files):
    if not p.get("ci.timeouts"):
        return None
    bad = []
    for f in workflows(files):
        jobs = re.search(r"(?ms)^jobs:[^\n]*\n(.*?)(?=^\S|\Z)", read(repo, f))
        for name, body in re.findall(r"(?ms)^ {2}([\w-]+):[^\n]*\n(.*?)(?=^ {2}[\w-]+:|\Z)", jobs[1] if jobs else ""):
            if "runs-on:" in body and not re.search(r"(?m)^ {4}timeout-minutes:", body):
                bad.append(f"{name} in {Path(f).name}")
    return verdict(bad, "Jobs with no timeout-minutes")


@rule("ci.no_pull_request_target")
def _target(p, repo, files):
    if not p.get("ci.no_pull_request_target"):
        return None
    return verdict([Path(f).name for f in workflows(files) if re.search(r"(?m)^[^#\n]*\bpull_request_target\b", read(repo, f))], "Uses pull_request_target")


LOCKS = {
    "package.json": ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb"),
    "pyproject.toml": ("uv.lock", "poetry.lock", "pdm.lock", "pylock.toml", "requirements.txt"),
    "Cargo.toml": ("Cargo.lock",),
    "go.mod": ("go.sum",),
    "Gemfile": ("Gemfile.lock",),
    "composer.json": ("composer.lock",),
}


@rule("deps.lockfile")
def _lock(p, repo, files):
    used = [m for m in LOCKS if m in files]
    if not p.get("deps.lockfile") or not used:
        return None
    return verdict([f"{m} needs {' or '.join(LOCKS[m][:3])}" for m in used if not any(x in files for x in LOCKS[m])], "No lockfile")


@rule("deps.updates")
def _updates(p, repo, files):
    if not p.get("deps.updates"):
        return None
    known = {".github/dependabot.yml", ".github/dependabot.yaml", "renovate.json", "renovate.json5", ".github/renovate.json", ".github/renovate.json5", ".renovaterc", ".renovaterc.json"}
    return ("ok", "") if known & set(files) else ("fail", "Nothing keeps packages up to date. Add .github/dependabot.yml", bool(p.folders and known & will_add(p)))


def _tags(p: Profile, repo: Repo) -> list[str]:
    all_tags = repo.git("tag", "--sort=-creatordate").split()
    return [t for t in all_tags if re.search(p.get("releases.tag", r"^v?\d"), t)]


@rule("releases.tag")
def _tag(p, repo, files):
    want, tags = p.get("releases.tag"), repo.git("tag").split()
    if not want or not tags:
        return None
    return verdict([t for t in tags if re.match(r"v?\d", t) and not re.search(want, t)], f"Doesn't look like {want}")


@rule("releases.changelog")
def _changelog(p, repo, files):
    tags = _tags(p, repo)
    if not p.get("releases.changelog") or not tags:
        return None
    return ("ok", "") if tags[0].lstrip("v") in read(repo, "CHANGELOG.md") else ("fail", f"CHANGELOG.md doesn't mention {tags[0]}")


@rule("releases.signed_tags")
def _signed_tags(p, repo, files):
    tags = _tags(p, repo)
    if not p.get("releases.signed_tags") or not tags:
        return None
    return ("ok", "") if _signed(repo, "tag", tags[0]) else ("fail", f"{tags[0]} isn't signed (git tag -s)")


@functools.cache
def windows_sh() -> str:
    """The `sh` that comes with Git for Windows. Your commands run in it there, as Git's hooks do, so one profile means the same on every computer."""
    if found := shutil.which("sh"):
        return found
    git = subprocess.run(["git", "--exec-path"], capture_output=True, text=True).stdout.strip()
    return next((str(up / at) for up in Path(git).parents for at in ("bin/sh.exe", "usr/bin/sh.exe") if (up / at).is_file()), "") if git else ""


def run_command(repo: Repo, name: str, c: dict) -> Result:
    folder = (repo.root / c.get("folder", ".")).resolve()
    if not folder.is_relative_to(repo.root.resolve()) or not folder.is_dir():
        return Result(f"checks.{name}", "fail", f"No folder {c.get('folder')}")
    if os.name == "nt" and not windows_sh():
        return Result(f"checks.{name}", "fail", "Can't find `sh`, which runs your commands on Windows. It comes with Git for Windows")
    how: dict = {"args": [windows_sh(), "-c", c["run"]]} if os.name == "nt" else {"args": c["run"], "shell": True}
    try:
        r = subprocess.run(**how, cwd=folder, capture_output=True, text=True, errors="replace", timeout=60 * c.get("minutes", 10))
    except subprocess.TimeoutExpired:
        return Result(f"checks.{name}", "fail", f"Took longer than {c.get('minutes', 10)} minutes")
    tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-12:])
    return Result(f"checks.{name}", "ok") if r.returncode == 0 else Result(f"checks.{name}", "fail", f"`{c['run']}` failed\n{tail}")


def commands(p: Profile, when: str | None) -> dict[str, dict]:
    return {n: c for n, c in p.get("checks", {}).items() if when is None or when in c.get("when", ["ci"])}


def check(p: Profile, repo: Repo, run: bool = False, when: str | None = None) -> list[Result]:
    files, out = repo.files(), []
    for name, f in RULES:
        got = f(p, repo, files)
        if got:
            out.append(Result(name, *got))
    if run:
        out += [run_command(repo, n, c) for n, c in commands(p, when).items()]
    return out
