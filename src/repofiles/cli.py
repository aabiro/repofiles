"""repofiles: dotfiles set up your computer, repofiles set up your repos."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from repofiles import __version__, apply, arbiter, github, hooks, lock, profile, record, safeio
from repofiles.check import Result, check, commands
from repofiles.profile import Profile
from repofiles.repo import NoProfile, Repo, remote_key
from repofiles.schema import PROGRAMS, Mistake

MARKS = {"ok": "ok  ", "fail": "FAIL", "skip": "skip"}
PACK = ".github/repofiles.json"
RESERVATION = '# The top-level name arbiter is reserved for verified approval. Opt in only after enrollment.\n# arbiter = { method = "webauthn" }\n'
FIRST = (
    RESERVATION
    + f"""# Write your rules in agents/project.md. Set write to true to include them in AGENTS.md.
# To use examples, add extends = ["base", "agents"] above the first table.
# Every setting: https://github.com/aabiro/repofiles/blob/v{__version__}/docs/settings.md

about = "My repository rules"

[agents]
write = false
rules = ["project"]
keep_out = []

# Each gateway requires trusted enrollment and the arbiter setting above. Choose any paths to refuse in keep_out.
# Codex reads AGENTS.md directly. Other optional gateways are claude, copilot and gemini.
# To also use the Codex gateway, uncomment both lines below.
# [agents.hooks.codex]
# write = true
"""
)
EXAMPLE = (
    RESERVATION
    + f"""# Your own profile. It starts from "base" and changes what you like.
# Every setting: https://github.com/aabiro/repofiles/blob/v{__version__}/docs/settings.md

about = "The way I like my repos"
extends = ["base", "agents"]

[commits]
subject_max = 72
"""
)


def chosen(repo: Repo, names: list[str] | None = None) -> Profile:
    return profile.load(names or repo.names())


def need_trust(p: Profile) -> None:
    if not profile.trusted(p):
        raise Mistake(f"{p.title} came from somebody else and can run commands. Read it first, then: repofiles trust {' '.join(p.names)}")


def show(results: list[Result], everything: bool) -> int:
    bad = [r for r in results if r.state == "fail"]
    good = [r for r in results if r.state == "ok"]
    if len(results) == 1 and results[0].name == "files.conflicts":
        print("Only the built-in merge conflict check ran.")
    if not good and not bad:
        print("No active checks ran.")
        return 0
    if everything:
        print("\n".join(f"{MARKS[r.state]}  {r.name}" for r in results if r.state != "fail") + "\n")
    for title, some in (("For you to fix", [r for r in bad if not r.fixable]), ("`repofiles apply` does these for you", [r for r in bad if r.fixable])):
        if some:
            print(title + "\n")
            for r in some:
                print(f"  {r.name}\n    " + r.said.replace("\n", "\n    ") + "\n")
    print(f"{len(good)} good, {len(bad)} to fix" if bad else f"All {len(good)} good")
    return 1 if bad else 0


def c_init(a: argparse.Namespace) -> int:
    root = profile.checked_home()
    if root.exists() and any(root.iterdir()):
        raise Mistake(f"{root} is already there. Nothing was changed")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if a.source:
        if subprocess.run(["git", "clone", "-q", "--", a.source, str(root)]).returncode:
            raise Mistake("Couldn't clone it")
        print(f"Your repofiles are in {root}")
        return 0
    if subprocess.run(["git", "init", "-q", str(root)], capture_output=True).returncode:
        raise Mistake(f"Could not initialize Git in {root}")
    mine = root / "profiles" / "mine"
    mine.mkdir(parents=True, mode=0o700)
    profile.private_text(mine / "profile.toml", EXAMPLE if a.example else FIRST)
    profile.private_text(root / ".gitignore", "from/\ntrusted.json\n")
    if not a.example:
        (mine / "agents").mkdir(mode=0o700)
        profile.private_text(mine / "agents" / "project.md", "")
        print(f"Your blank rules page: {mine / 'agents' / 'project.md'}\nNo profile rules or hooks are enabled yet. The built-in merge conflict check still runs.")
    print(f"Made {root}\nYour profile: {mine / 'profile.toml'}\nNext, in a repo: repofiles use mine")
    return 0


def c_profiles(a: argparse.Namespace) -> int:
    rows = profile.listing()
    wide = max(len(n) for n, _, _ in rows)
    for name, kind, about in rows:
        print(f"{name:<{wide}}  {kind:<8}  {about}")
    return 0


def c_use(a: argparse.Namespace) -> int:
    p = profile.load(a.profile)
    apply.require_arbiter(p)
    repo = None if a.match else Repo(a.repo)
    key = a.match or repo.key
    if a.match:
        book = profile.repos()
        if book.get(key) != a.profile and any(profile.load(names).get("arbiter") for names in book.values()):
            raise Mistake("A guarded match cannot be replaced in bulk. Review your assignments in trusted settings")
    else:
        try:
            old = repo.names()
        except NoProfile:
            old = None
        if old and old != a.profile and (previous := profile.load(old)).get("arbiter"):
            need_trust(previous)
            arbiter.approve(previous, repo, "Change selected profile", lambda: {"new": a.profile, "fingerprint": profile.load(a.profile).fingerprint})
    profile.checked_home().mkdir(mode=0o700, parents=True, exist_ok=True)
    profile.assign(key, a.profile)
    print(f"{key} uses {p.title}\nSee what it would change: repofiles diff\nSee what doesn't match:   repofiles check")
    return 0


def c_show(a: argparse.Namespace) -> int:
    p = profile.load(a.profile) if a.profile else chosen(Repo(a.repo))
    if a.json:
        print(profile.pack(p), end="")
        return 0
    print(f"{p.title}\nfingerprint {p.fingerprint}\nfrom {', '.join(f.name for f in p.folders)}\n")
    for key in sorted(p.settings):
        print(f"{key} = {json.dumps(p.settings[key], ensure_ascii=False)}")
    return 0


def c_check(a: argparse.Namespace) -> int:
    if a.all:
        worst = 0
        for key, names in sorted(profile.repos().items()):
            folder = Path(key)
            if "*" in key or not folder.is_dir():
                continue
            print(f"\n{key}")
            worst = max(worst, show(check(profile.load(names), Repo(folder)), False))
        return worst
    repo = Repo(a.repo)
    p = profile.unpack(Path(a.pack)) if a.pack else chosen(repo, a.profile)
    when = "ci" if a.ci else None
    if a.run:
        need_trust(p)
        try:
            selected = chosen(repo)
        except NoProfile:
            selected = p
        apply.require_arbiter(selected)
        apply.require_arbiter(p)
        if selected.get("arbiter") or p.get("arbiter"):
            if a.pack or a.profile or not selected.get("arbiter"):
                raise Mistake("Run approved commands from the assigned profile only. Packs and overrides can be checked without --run")
            if commands(p, when):
                arbiter.approve(p, repo, "Run project checks", lambda: {"checks": commands(p, when)})
    results = check(p, repo, a.run, when)
    if a.record:
        record.write(Path(a.record), record.make(p, repo, results))
    if a.json:
        print(json.dumps([r.__dict__ for r in results], indent=2))
        return 1 if any(r.state == "fail" for r in results) else 0
    print(f"{repo.key} against {p.title}\n")
    return show(results, a.verbose)


def c_apply(a: argparse.Namespace) -> int:
    repo = Repo(a.repo)
    p = chosen(repo)
    only_look = a.command == "diff"
    if not only_look:
        need_trust(p)
    force = getattr(a, "force", False)
    setup = apply.Setup(p, repo, force)
    steps = setup.steps()
    if not only_look and p.get("arbiter") and steps:
        if any(s.do is None for s in steps) or len(setup.effects) != len(steps):
            raise Mistake("Manual steps remain. Nothing applied. Run repofiles diff and resolve them before approval")

        def describe() -> dict:
            fresh = apply.Setup(p, repo, force)
            planned = fresh.steps()
            if len(planned) != len(steps) or any(s.do is None for s in planned) or fresh.effects != setup.effects:
                raise Mistake("The plan changed. Nothing applied. Inspect a new diff")
            return {"force": force, "git_directory": str(repo.common), "changes": fresh.effects}

        arbiter.approve(p, repo, "Apply repository settings", describe)
    for s in steps:
        if s.do and not only_look:
            s.do()
        print(("  " if s.do else "- ") + s.said)
    todo = sum(s.do is not None for s in steps)
    if not steps:
        print("Nothing to change")
    if todo:
        print(f"{todo} to do. To do them: repofiles apply" if only_look else f"Done: {todo}")
    if len(steps) > todo:
        print(f"Needs manual review: {len(steps) - todo}. Run repofiles check to see what still fails.")
    return 0


def c_hook(a: argparse.Namespace) -> int:
    repo = Repo(".")
    try:
        names = repo.names()
    except NoProfile as e:
        if a.require_arbiter:
            raise Mistake("A protected hook needs an assigned profile with verified approval") from None
        print(f"repofiles: {e}. No checks ran", file=sys.stderr)
        return 0
    p = profile.load(names)  # An assigned but unreadable profile must stop the operation.
    need_trust(p)
    apply.require_arbiter(p)
    if a.require_arbiter and not p.get("arbiter"):
        raise Mistake("The guarded hook requires the arbiter. Inspect the selected profile")
    faults = hooks.hook(p, repo, a.name, a.args, sys.stdin.read() if a.name == "pre-push" else "")
    if faults:
        print(f"\nrepofiles stopped this {'push' if a.name == 'pre-push' else 'commit'}:\n" + "\n".join(f"  - {f}" for f in faults) + "\n", file=sys.stderr)
    return 1 if faults else 0


def c_agents(a: argparse.Namespace) -> int:
    print(apply.agents_text(chosen(Repo(a.repo), a.profile)), end="")
    return 0


def c_github(a: argparse.Namespace) -> int:
    repo = Repo(a.repo)
    p = chosen(repo)
    host, _, slug = (a.name and f"github.com/{a.name}" or remote_key(repo.remote)).partition("/")
    if host != "github.com" or slug.count("/") != 1:
        raise Mistake("This repo isn't on GitHub yet. Or name it: repofiles github --name owner/repo")
    changes, notes = github.plan(p, slug)
    print(f"{slug} on GitHub\n")
    for c in changes:
        print(f"  {c.said}")
    for n in notes:
        print(f"- {n}")
    if notes:
        raise Mistake("GitHub checks are incomplete. No changes were made. Resolve the warnings and try again")
    if not changes:
        print("Nothing to change")
        return 0
    if not a.apply:
        print(f"\n{len(changes)} to change. To do it: repofiles github --apply")
        return 1
    need_trust(p)
    apply.require_arbiter(p)

    def describe() -> dict:
        current, problems = github.plan(p, slug)
        if problems or current != changes:
            raise Mistake("GitHub settings changed or the recheck is incomplete. No changes were made. Plan them again")
        return {"target": slug, "requests": [vars(c) for c in current]}

    if p.get("arbiter"):
        arbiter.approve(p, repo, "Change GitHub settings", describe)
    else:
        if not a.yes:
            try:
                if input(f"\nChange these on {slug}? Type yes: ").strip().lower() != "yes":
                    print("Nothing was changed")
                    return 1
            except EOFError:
                raise Mistake("Nobody is here to say yes. Add --yes if you mean it") from None
        describe()
    bad = github.carry_out(changes)
    for b in bad:
        print(f"FAIL  {b}")
    if bad:
        print(f"Stopped. GitHub confirmed {len(changes) - len(bad)} of {len(changes)} requests. Earlier changes may already be live")
        return 1
    print(f"Done: {len(changes)}")
    return 0


def c_get(a: argparse.Namespace) -> int:
    key = remote_key(a.url)
    name = "/".join(key.split("/")[1:]) if key else Path(a.url).resolve().name
    if name.count("/") > 0:
        name = name.split("/")[0]
    if not profile.NAME.match(name):
        raise Mistake(f"Can't make a name out of {a.url}")
    root = profile.checked_home()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    into = root / "from" / name
    if into.is_symlink() or into.parent.is_symlink():
        raise Mistake("The directory for borrowed profiles cannot be a link")
    if into.exists():
        r = subprocess.run(["git", "-C", str(into), "pull", "-q", "--ff-only"])
        if r.returncode:
            raise Mistake("Couldn't update it")
        print(f"Updated {name}. If its profiles changed, you'll be asked to trust them again")
    else:
        into.parent.mkdir(parents=True, exist_ok=True)
        if subprocess.run(["git", "clone", "-q", "--depth", "1", "--", a.url, str(into)]).returncode:
            raise Mistake("Couldn't get it")
        print(f"Got {name}, in {into}")
    if (into / "profiles").is_dir():
        found = [f"{name}/{f.parent.name}" for f in sorted((into / "profiles").glob("*/profile.toml"))]
        for f in found:
            print(f"  {f}")
        print("Read them before you use them. They can run commands on your computer")
    return 0


def c_trust(a: argparse.Namespace) -> int:
    p = profile.load(a.profile)
    if p.get("checks"):
        print("It can run:\n" + "\n".join(f"  {n}: {c['run']}" for n, c in p.get("checks").items()))
    profile.trust(p)
    print(f"Trusted {p.title} at {p.fingerprint[:12]}. If anything in it changes, you'll be asked again")
    return 0


def c_lock(a: argparse.Namespace) -> int:
    root = profile.checked_home(changing_lock=True)
    if not root.is_dir():
        raise Mistake("There is no ~/.repofiles yet")
    getattr(lock, a.command)(root, a.hard)
    print(f"{root} is {'locked' if a.command == 'lock' else 'open'}")
    return 0


def c_pack(a: argparse.Namespace) -> int:
    repo = Repo(a.repo)
    p = chosen(repo)
    apply.require_arbiter(p)
    path = safeio.local(repo.root, PACK)
    packed = profile.pack(p).encode()
    if path.is_file():
        if path.read_bytes() == packed:
            print(f"{PACK} is up to date")
            return 0
        profile.unpack(path)  # A different file at this name belongs to the owner.
    if p.get("arbiter"):
        arbiter.approve(p, repo, "Write rules pack", lambda: apply.file_effect(PACK, safeio.snapshot(safeio.local(repo.root, PACK)), packed.decode(), 0o644))
    if path.is_file():
        apply.Setup(p, repo).aside(PACK, path)
    path.parent.mkdir(exist_ok=True)
    safeio.write(path, packed, 0o644)
    print(f"Wrote {PACK}. Commit it, and a build server can check this repo without your ~/.repofiles")
    return 0


def c_sign(a: argparse.Namespace) -> int:
    print(f"Wrote {record.sign(Path(a.record), Path(a.key).expanduser())}")
    return 0


def c_verify(a: argparse.Namespace) -> int:
    repo = Repo(a.repo)
    p = profile.load(a.profile) if a.profile else None
    lines = record.verify(Path(a.record), repo, p, Path(a.signers) if a.signers else None, a.who)
    if not a.signers:
        print("Signature not checked. Supply --signers and --who to verify a signer.")
    for good, said in lines:
        print(f"{'ok  ' if good else 'FAIL'}  {said}")
    return 0 if all(g for g, _ in lines) else 1


def _diagnose_repo(folder: Path) -> int:
    repo = Repo(folder)
    print(f"Git root: {repo.root}")
    p = chosen(repo)
    print(f"{repo.key} uses {p.title}")
    bad = 0
    if not profile.trusted(p):
        print("FAIL  This profile has not been trusted at its current fingerprint")
        bad += 1
    if p.get("arbiter"):
        try:
            print(arbiter.status())
            if not arbiter.channel().is_socket():
                print("No listener. Protected requests will be refused until the owner runs repofiles arbiter listen")
        except Mistake as error:
            print(f"FAIL  {error}")
            bad += 1
    else:
        print("No independent approval configured for this profile")
    if p.get("git.hooks"):
        problems = hooks.installation(repo, bool(p.get("arbiter")))
        if problems:
            print("FAIL  " + "\nFAIL  ".join(problems))
            bad += 1
        else:
            print("ok    Local Git hook files match and are executable")
    else:
        print("Git hooks are not requested by this profile")
    results = {r.name: r for r in check(p, repo) if r.name.startswith("agents.hooks.")}
    for program in PROGRAMS:
        row = results.get(f"agents.hooks.{program}")
        hook = apply.hook_for(p, program)
        if program == "claude" and hook.get("write") is True:
            launch = os.environ.get("CLAUDE_PROJECT_DIR")
            if folder.resolve() != repo.root.resolve() or (launch and Path(launch).resolve() != repo.root.resolve()):
                print(f"FAIL  claude: open {repo.root} as the project and start a new session at that root. A child session may miss the hook")
                bad += 1
        if row and row.state == "fail":
            print(f"FAIL  {program}: {row.said}")
            bad += 1
        elif hook.get("write") is True:
            print(f"ok    {program}: gateway files match. Client trust and execution are unverified")
            if program == "codex":
                print("      Review the entry and script, then check /hooks in the trusted local project")
        elif hook.get("write") is False:
            print(f"ok    {program}: off, no gateway found")
        elif hook:
            print(f"FAIL  {program}: settings without write do not install a gateway")
            bad += 1
        else:
            print(f"      {program}: no choice, no gateway found")
    return bad


def c_doctor(a: argparse.Namespace) -> int:
    root = profile.home()
    print(f"repofiles {__version__}, Python {sys.version.split()[0]}")
    note = " (not made yet: repofiles init)"
    if root.is_dir():
        note = " (directory locked or read-only)" if lock.is_locked(root) else " (directory writable)"
    print(f"Your repofiles: {root}{note}")
    profile.checked_home(changing_lock=True)
    for tool, why in (("git", "everything"), ("gh", "the github command"), ("ssh-keygen", "sign and verify")):
        print(f"{tool}: {shutil.which(tool) or 'not found, needed for ' + why}")
    bad = 0
    for name, _, _ in profile.listing():
        try:
            profile.load([name])
        except Mistake as e:
            bad += 1
            print(f"FAIL  {name}: {e}")
    print(f"{len(profile.listing()) - bad} profiles read without a problem")
    if a.repo is not None:
        bad += _diagnose_repo(Path(a.repo))
    return 1 if bad else 0


def c_arbiter(a: argparse.Namespace) -> int:
    return arbiter.command(a.action)


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="repofiles", description="Dotfiles set up your computer. Repofiles sets up your repos.")
    top.add_argument("--version", action="version", version=__version__)
    sub = top.add_subparsers(dest="command", required=True, metavar="command")

    def add(name, run, about, repo=False):
        s = sub.add_parser(name, help=about, description=about)
        s.set_defaults(run_it=run)
        if repo:
            s.add_argument("--repo", default=".", help="folder of the repo (this one)")
        return s

    s = add("init", c_init, "Make ~/.repofiles, or bring yours from another computer")
    choice = s.add_mutually_exclusive_group()
    choice.add_argument("--from", dest="source", help="Git address of your own repofiles")
    choice.add_argument("--example", action="store_true", help="start with the base and agents profiles instead of a blank rules page")
    add("profiles", c_profiles, "List the profiles you can use")
    s = add("use", c_use, "Choose the profiles for a repo", True)
    s.add_argument("profile", nargs="+")
    s.add_argument("--match", help="many repos at once, such as 'github.com/me/*'")
    s = add("show", c_show, "Print the finished settings", True)
    s.add_argument("profile", nargs="*")
    s.add_argument("--json", action="store_true")
    s = add("check", c_check, "See what doesn't match. Changes nothing", True)
    s.add_argument("--profile", nargs="+")
    s.add_argument("--all", action="store_true", help="every repo you chose a profile for by folder")
    s.add_argument("--run", action="store_true", help="also run your own commands, such as tests")
    s.add_argument("--ci", action="store_true", help="with --run: only the commands meant for a build server")
    s.add_argument("--pack", help="use this pack instead of ~/.repofiles")
    s.add_argument("--record", help="write the result and fingerprints to this file")
    s.add_argument("--json", action="store_true")
    s.add_argument("-v", "--verbose", action="store_true", help="also list what is fine")
    add("diff", c_apply, "See what apply would do", True)
    s = add("apply", c_apply, "Set the repo up: Git settings, hooks, starter files, agent rules", True)
    s.add_argument("--force", action="store_true", help="also replace files you changed. Yours are kept in .git/repofiles")
    s = add("agents", c_agents, "Print the rules for AI agents", True)
    s.add_argument("--profile", nargs="+")
    s = add("github", c_github, "Compare the settings on GitHub. Changes nothing without --apply", True)
    s.add_argument("--name", help="owner/repo, if it isn't the origin")
    s.add_argument("--apply", action="store_true", help="make the changes, after asking")
    s.add_argument("--yes", action="store_true", help="skip the ordinary prompt only. Verification and Arbiter still apply")
    s = add("get", c_get, "Get somebody else's profiles, or update them")
    s.add_argument("url")
    s = add("trust", c_trust, "Allow a borrowed profile to run its commands")
    s.add_argument("profile", nargs="+")
    for name, about in (("lock", "Close ~/.repofiles so nothing changes it by accident"), ("unlock", "Open it again")):
        s = add(name, c_lock, about)
        s.add_argument("--hard", action="store_true", help="needs your password, so an agent can't undo it")
    add("pack", c_pack, "Write the settings into the repo for a build server", True)
    s = add("sign", c_sign, "Sign a record with your SSH key")
    s.add_argument("record")
    s.add_argument("--key", required=True)
    s = add("verify", c_verify, "Check a record", True)
    s.add_argument("record")
    s.add_argument("--profile", nargs="+", help="also compare the rules")
    s.add_argument("--signers", help="an SSH allowed_signers file")
    s.add_argument("--who", help="whose signature to expect")
    s = add("arbiter", c_arbiter, "Enroll a passkey on a trusted device or review one request")
    s.add_argument("action", choices=["enroll", "add-key", "listen", "status"])
    s = add("doctor", c_doctor, "Check the settings directory without writing to it")
    s.add_argument("--repo", help="also inspect the selected profile, local Git hooks and four gateway installations")
    s = add("hook", c_hook, "Run a Git hook. Git calls this for you")
    s.add_argument("--require-arbiter", action="store_true", help="refuse missing or unprotected assignments")
    s.add_argument("name", choices=hooks.HOOKS)
    s.add_argument("args", nargs="*")
    return top


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    try:
        return a.run_it(a)
    except Mistake as e:
        print(f"repofiles: {e}", file=sys.stderr)
        return 2
    except UnicodeError:
        print("repofiles: a text file is not valid UTF-8. Review it before making changes", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"repofiles: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
