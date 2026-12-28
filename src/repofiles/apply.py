"""Set a repo up from its profile. It never deletes, and it never writes over something you changed."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import textwrap
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from repofiles import gateway, passkey, safeio
from repofiles.hooks import HOOKS, script
from repofiles.profile import Profile
from repofiles.repo import Repo
from repofiles.schema import PROGRAMS, Mistake

START = "<!-- repofiles:start. Change these rules in your profile, not here. -->"
END = "<!-- repofiles:end -->"


@dataclass
class Step:
    said: str
    do: Callable[[], None] | None = None  # none: left alone, and `said` tells why


def _page(p: Profile, name: str) -> str:
    return p.find("agents", f"{name}.md").read_text("utf-8").strip()


def agents_text(p: Profile) -> str:
    """The rules for AI agents. Half are pages somebody wrote; the rest come from the settings, so they always agree with the checks."""
    out = ["# Rules for this repo"]
    if p.get("agents.read_first"):
        out.append("## Read first\n\n" + "\n".join(f"- [{Path(f).stem.replace('-', ' ').capitalize()}]({f})" for f in p.get("agents.read_first")))
    if p.get("checks"):
        out.append(
            "## Commands\n\n"
            + "\n".join(f"- {n.capitalize()}: `{c['run']}`" + (f" in `{c['folder']}`" if c.get("folder") else "") + (f". {c['about']}" if c.get("about") else "") for n, c in p.get("checks").items())
        )
    git = []
    guarded = " and ".join(f"`{b}`" for b in p.get("branches.protected", []))
    if guarded:
        if not p.get("branches.direct_push", True):
            git.append(f"Don't push to {guarded}. Push a branch and open a pull request.")
        if not p.get("branches.force_push", False):
            git.append(f"Never rewrite or delete {guarded}.")
    if p.get("branches.name"):
        git.append(f"Branch names match `{p.get('branches.name')}`.")
    if p.get("commits.style") == "conventional":
        types = p.get("commits.types", [])
        git.append(f"Commit messages look like `{(types or ['feat'])[0]}: add a login page`." + (f" Types: {', '.join(types)}." if types else ""))
    if p.get("commits.subject_max"):
        git.append(f"Keep the first line of a commit to {p.get('commits.subject_max')} characters.")
    if p.get("commits.body_required"):
        git.append("Say why under the first line.")
    if p.get("commits.ticket"):
        git.append(f"Every commit mentions a ticket that looks like `{p.get('commits.ticket')}`.")
    if p.get("commits.signed"):
        git.append("Commits are signed. If signing fails, stop and ask. Don't turn it off.")
    if git:
        out.append("## Git\n\n" + "\n".join(f"- {g}" for g in git))
    if p.get("agents.keep_out"):
        out.append("## Ask before changing\n\n" + "\n".join(f"- `{k}`" for k in p.get("agents.keep_out")))
    out += [_page(p, r) for r in p.get("agents.rules", [])]
    return "\n\n".join(out) + "\n"


def agents_block(p: Profile) -> str:
    return f"{START}\n{agents_text(p)}{END}"


COPILOT_CONFIG = ".github/hooks/repofiles.json"
COPILOT_SCRIPT = ".github/hooks/repofiles.py"


def hook_for(p: Profile, program: str) -> dict:
    """What the profile says about the hooks of one agent program."""
    return p.get("agents.hooks", {}).get(program, {})


def keep_out(p: Profile, whose: str) -> list[str]:
    """The paths a hook refuses, once each one is known to stay inside the repo. Looked at only after inheritance, and only for a hook that is written."""
    protected = p.get("agents.keep_out", [])
    for path in protected:
        if re.search(r"[\\:\x00]", path) or any(part in ("", ".", "..") for part in path.removesuffix("/").split("/")):
            raise Mistake(f"{whose} hooks need repo-relative paths in agents.keep_out")
    return protected


def copilot_left(root: Path) -> list[str]:
    """What is still in a repo of Copilot's gateway: the file that registers it, and its script."""
    return [name for name in (COPILOT_CONFIG, COPILOT_SCRIPT) if (root / name).exists()]


def require_arbiter(p: Profile, program: str | None = None) -> None:
    """Inspect the effective profile, after old names, parents and overrides have been resolved."""
    for name in (program,) if program else PROGRAMS:
        if hook_for(p, name).get("write") is True and p.get("arbiter") != passkey.METHOD:
            raise Mistake(
                f'agents.hooks.{name}: write = true requires [arbiter] with method = "webauthn". '
                "An earlier gateway may still run without approval. Pause the client, enroll, review the diff and apply again"
            )


def reserved_copy(name: str) -> bool:
    """A starter file cannot install a gateway outside its checked setup path."""
    target = PureWindowsPath(name).as_posix().casefold()
    return target in {COPILOT_CONFIG, COPILOT_SCRIPT} or any(target in (item.file, item.script) for item in gateway.PROGRAMS.values())


def copilot_files(p: Profile) -> dict[str, str]:
    if not hook_for(p, "copilot").get("write"):
        return {}
    keep_out(p, "Copilot")
    require_arbiter(p, "copilot")
    hooks = {"preToolUse": [{"type": "command", "bash": gateway.command(COPILOT_SCRIPT, phase="pre"), "timeoutSec": 150}]}
    if p.get("agents.after_edit"):
        hooks["postToolUse"] = [{"type": "command", "bash": gateway.command(COPILOT_SCRIPT, phase="post"), "timeoutSec": 10}]
    return {
        COPILOT_SCRIPT: gateway.guarded("copilot", p.fingerprint),
        COPILOT_CONFIG: json.dumps({"version": 1, "hooks": hooks}, indent=2) + "\n",
    }


def gateway_script(p: Profile, name: str) -> str:
    """Only generate a gateway for an enabled client with verified approval."""
    if hook_for(p, name).get("write") is not True:
        raise Mistake(f"agents.hooks.{name} is not enabled")
    keep_out(p, gateway.PROGRAMS[name].title)
    require_arbiter(p, name)
    return gateway.guarded(name, p.fingerprint)


class Setup:
    def __init__(self, p: Profile, repo: Repo, force: bool = False):
        self.p, self.repo, self.force = p, repo, force
        self.effects: list[dict] = []
        self.book = safeio.local(repo.common, "repofiles/written.json")
        try:
            self.wrote: dict[str, str] = json.loads(self.book.read_text("utf-8")) if self.book.is_file() else {}
        except (ValueError, UnicodeError):
            raise Mistake("Cannot read the local record of managed files. Nothing was changed") from None
        if not isinstance(self.wrote, dict):
            raise Mistake("Invalid local record of managed files. Nothing was changed")
        stamp, n = time.strftime("%Y-%m-%d-%H%M%S"), 1
        self.backup = repo.common / "repofiles" / "before" / stamp
        while self.backup.exists():  # a run earlier in this second keeps its copies there, so this run takes a folder of its own
            n += 1
            self.backup = self.backup.with_name(f"{stamp}-{n}")

    # Files

    def inside(self, name: str) -> Path:
        """A path in the repo. Not outside it, not in .git, and not through a link that leads away."""
        return safeio.local(self.repo.root, name)

    def aside(self, name: str, path: Path) -> None:
        """Keep what is in a file before it is written again. A copy that is kept is never written over."""
        safeio.local(self.repo.common, str(self.backup.relative_to(self.repo.common) / "copy"))
        self.backup.mkdir(mode=0o700, parents=True, exist_ok=True)
        flat = name.replace("\\", "__").replace("/", "__")
        kept, n = self.backup / flat, 1
        while kept.exists():  # the same file a second time in one run: the first copy is the one from before the run
            n += 1
            kept = self.backup / f"{n}__{flat}"
        target = safeio.local(self.repo.common, str(kept.relative_to(self.repo.common)))
        safeio.write(target, path.read_bytes(), exclusive=True)

    def note(self) -> None:
        self.book.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        safeio.write(safeio.local(self.repo.common, "repofiles/written.json"), json.dumps(self.wrote, indent=2, sort_keys=True).encode())

    def save(self, name: str, text: str, mode: int = 0o644) -> Callable[[], None]:
        before = safeio.snapshot(self.inside(name))
        if self.p.get("arbiter"):
            self.effects.append(file_effect(name, before, text, mode))

        def do() -> None:
            path = self.inside(name)
            if safeio.snapshot(path) != before:
                raise Mistake(f"{name} changed after the plan was made. Left it alone. Run repofiles diff again")
            if before is not None:
                self.aside(name, path)
            path.parent.mkdir(parents=True, exist_ok=True)
            safeio.write(path, text.encode(), mode)
            self.wrote[name] = _sum(text.replace("\r\n", "\n"))
            self.note()

        return do

    def fill(self, text: str) -> str:
        host, _, name = self.repo.key.rpartition("/")
        owner = host.rpartition("/")[2] if "/" in host and self.repo.remote else ""
        words = {"repo": name, "owner": owner, "year": time.strftime("%Y"), "branch": self.p.get("git.default_branch", "main")}
        return re.sub(r"\{\{repofiles\.(\w+)\}\}", lambda m: words.get(m[1], m[0]), text)

    def copies(self) -> list[Step]:
        out = []
        for name, source in self.p.get("files.copy", {}).items():
            if reserved_copy(name):
                raise Mistake(f"{name} is reserved for a gateway. Take it out of files.copy and configure agents.hooks")
            if (self.p.get("agents.write") and name == "AGENTS.md") or (self.p.get("agents.claude") and name == "CLAUDE.md"):
                raise Mistake(f"{name} cannot be both a copied file and a generated rules file")
            path, src = self.inside(name), self.p.find("files", source)
            text = self.fill(src.read_text("utf-8"))
            mode = 0o755 if os.access(src, os.X_OK) else 0o644
            if not path.exists():
                out.append(Step(f"Add {name}", self.save(name, text, mode)))
                continue
            now = path.read_text("utf-8", "replace")
            if now == text:
                continue
            if self.wrote.get(name) == _sum(now):
                out.append(Step(f"Update {name}", self.save(name, text, mode)))
            elif self.force:
                out.append(Step(f"Replace {name}, keeping yours in {self.backup}", self.save(name, text, mode)))
            else:
                out.append(Step(f"Left {name} alone: it's yours"))
        return out

    def agents(self) -> list[Step]:
        out = []
        if self.p.get("agents.write"):
            block, path = agents_block(self.p), self.inside("AGENTS.md")
            now = path.read_bytes().decode("utf-8") if path.exists() else ""
            line = "\r\n" if "\r\n" in now else "\n"
            block = block.replace("\n", line)
            if START in now or END in now:
                if now.count(START) != 1 or now.count(END) != 1 or now.index(START) > now.index(END):
                    raise Mistake("AGENTS.md has incomplete or ambiguous repofiles markers. Review it by hand")
                text = now[: now.index(START)] + block + now[now.index(END) + len(END) :]
            else:
                separator = "" if not now else line if now.endswith("\n") else line * 2
                text = now + separator + block + line
            if text != now:
                if START in now and self.wrote.get("AGENTS.md") != _sum(now.replace("\r\n", "\n")) and not self.force:
                    out.append(Step("Left AGENTS.md alone. Review the existing block before using repofiles apply --force"))
                else:
                    out.append(Step("Update the rules in AGENTS.md" if START in now else "Add rules to AGENTS.md", self.save("AGENTS.md", text)))
        if self.p.get("agents.claude"):
            path = self.inside("CLAUDE.md")
            now = path.read_bytes().decode("utf-8") if path.exists() else ""
            if not re.search(r"(?m)^@AGENTS\.md\s*$", now):
                line = "\r\n" if "\r\n" in now else "\n"
                text = "@AGENTS.md" + line + (line + now if now else "")
                out.append(Step("Point CLAUDE.md to AGENTS.md", self.save("CLAUDE.md", text)))
        return out

    def copilot(self) -> list[Step]:
        on = hook_for(self.p, "copilot").get("write")
        if not on:
            still = copilot_left(self.repo.root)
            message = gateway.off if on is False else gateway.unmanaged
            return [Step(message("Copilot", still))] if still else []
        out = []
        for name, text in copilot_files(self.p).items():
            path = self.inside(name)
            if path.parent.resolve() != self.repo.root.resolve() / ".github/hooks" or any(self.inside(f).resolve() == path for f in self.p.get("files.copy", {})):
                raise Mistake(f"Copilot hooks need their own path at {name}")
            if path.exists():
                now = path.read_text("utf-8", "replace")
                if now == text:
                    continue
                if self.wrote.get(name) != _sum(now):
                    raise Mistake(f"Left {name} alone. Review your changes before regenerating Copilot hooks")
            out.append(Step(f"{'Update' if path.exists() else 'Add'} {name}", self.save(name, text)))
        return out

    def gateways(self) -> list[Step]:
        """The repofiles gateway for the programs that keep their hooks in a JSON file of the owner's: a script, and one entry in that file.
        Both are written when the profile switches the hook on. When it switches the hook off, nothing is taken away: `apply` says
        what is still there, and a person takes it out."""
        out = []
        for name, program in gateway.PROGRAMS.items():
            on = hook_for(self.p, name).get("write")
            if not on:
                still = gateway.left(self.repo.root, name)
                message = gateway.off if on is False else gateway.unmanaged
                out += [Step(message(program.title, still))] if still else []
                continue
            text = gateway_script(self.p, name)
            try:
                mine = {file: self.inside(file).resolve() for file in (program.script, program.file)}
            except Mistake:
                raise Mistake(f"The {program.title} gateway can't be written: {program.script} or {program.file} is a link, or lies behind one") from None
            for file, path in mine.items():
                if any(self.inside(f).resolve() == path for f in self.p.get("files.copy", {})):
                    raise Mistake(f"The {program.title} gateway needs {file} for itself. Take it out of files.copy")
            scripts = self.script_step(program.script, text)
            out += scripts
            if not any(s.do is None for s in scripts):
                out += self.entry_step(name)
        return out

    def script_step(self, name: str, text: str) -> list[Step]:
        """Write the gateway's script. A script that is not as repofiles writes it is left alone: somebody may have changed it by hand."""
        path = self.inside(name)
        if not path.exists():
            return [Step(f"Add {name}", self.save(name, text))]
        now = path.read_text("utf-8", "replace")
        if now == text:
            return []
        if self.wrote.get(name) == _sum(now) or gateway.unchanged(now, name):
            return [Step(f"Update {name}", self.save(name, text))]
        if self.force:
            return [Step(f"Replace {name}, keeping yours in {self.backup}", self.save(name, text))]
        return [Step(f"Left {name} alone: it isn't as this version of repofiles writes it. To replace it and keep a copy: repofiles apply --force")]

    def entry_step(self, name: str) -> list[Step]:
        """Put the gateway's entry into the program's own file, in place. Every other letter of that file is the owner's and stays."""
        program = gateway.PROGRAMS[name]
        file, path = program.file, self.inside(program.file)
        try:
            now = gateway.read(path)
            new = gateway.registered(now, name)
        except Mistake as why:
            return [Step(f"Left {file} alone: it {why}. To switch the gateway on, put this in it yourself:\n" + textwrap.indent(gateway.by_hand(name), "    ").rstrip())]
        if new == now:
            return []
        if now is None:
            return [Step(f"Add {file}", self.save(file, new))]
        said = f"Update the repofiles gateway in {file}" if gateway.SCRIPT in now else f"Add the repofiles gateway to {file}"
        return [Step(said, self.save(file, new, stat.S_IMODE(path.stat().st_mode)))]

    # Git

    def config(self) -> list[Step]:
        out = []
        for key, value in self.p.get("git.config", {}).items():
            if not re.fullmatch(r"[A-Za-z][\w-]*(\.[^\n=]+)?\.[A-Za-z][\w-]*", key) or RISKY.match(key):
                raise Mistake(f"git.config: {key} can run programs or isn't a setting. Set it yourself if you want it")
            existing = self.repo.git("config", "--local", "--get", key, ok=(0, 1))
            if existing.strip() != str(value):
                self.effects.append({"git_config": key, "before": existing, "set": str(value)})
                out.append(Step(f"Set {key} = {value}", lambda k=key, v=value: self.repo.git("config", "--local", k, str(v)) and None))
        return out

    def _upgrade_git_hook(self, name: str, text: str, before: tuple[bytes, int]) -> Step:
        """Upgrade only an exact, unmodified standard hook from this Python installation."""
        self.effects.append(file_effect(f"Git hooks/{name}", before, text, 0o755))

        def upgrade() -> None:
            path = safeio.local(self.repo.common, f"hooks/{name}")
            if safeio.snapshot(path) != before:
                raise Mistake(f"{name} changed after the plan was made. Left it alone")
            self.aside(f"hooks/{name}", path)
            _script(path, text, before)

        return Step(f"Back up the standard {name} hook and require Arbiter", upgrade)

    def hooks(self) -> list[Step]:
        if not self.p.get("git.hooks"):
            return []
        guarded = bool(self.p.get("arbiter"))
        if own := self.repo.git("config", "--get", "core.hooksPath", ok=(0, 1)).strip():
            if guarded:
                return [Step(f"Left core.hooksPath = {own} alone. Review the custom hooks before enabling Arbiter")]
            return [Step(f'Left the hooks alone: another tool keeps them in {own}. Add `repofiles hook <name> "$@"` there')]
        out = []
        for name in HOOKS:
            path = safeio.local(self.repo.common, f"hooks/{name}")
            before = safeio.snapshot(path)
            text = script(name, guarded)
            if guarded and before is not None:
                content, mode = before
                if content == text.encode() and os.access(path, os.X_OK):
                    continue
                if content != script(name).encode():
                    out.append(Step(f"Left your {name} hook alone. Review its contents and executable permissions before enabling Arbiter"))
                elif mode & 0o7022 or mode & 0o700 != 0o700 or not os.access(path, os.W_OK | os.X_OK):
                    out.append(Step(f"Left the {name} hook alone. Review its permissions before enabling Arbiter"))
                else:
                    out.append(self._upgrade_git_hook(name, text, before))
            elif before is not None and before[0] != text.encode():
                out.append(Step(f'Left your {name} hook alone. Add this line to it: repofiles hook {name} "$@"'))
            elif before is None or not os.access(path, os.X_OK):
                if guarded:
                    self.effects.append(file_effect(f"Git hooks/{name}", before, text, 0o755))
                out.append(Step(f"Install the {name} hook", lambda q=path, t=text, old=before: _script(q, t, old)))
        return out

    def steps(self) -> list[Step]:
        require_arbiter(self.p)
        return self.config() + self.hooks() + self.copilot() + self.gateways() + self.copies() + self.agents()


# Git settings that name a program to run. A shared profile must not plant one.
RISKY = re.compile(
    r"(?i)(alias\.|core\.(hookspath|fsmonitor|sshcommand|editor|pager|askpass|gitproxy|attributesfile|excludesfile|worktree)|credential\.|filter\.|include(if)?\.|url\."
    r"|diff\..*(command|textconv|external)|diff\.external|merge\..*\.driver|mergetool\.|difftool\.|gpg\.(.*\.)?program|sequence\.editor|pager\.|remote\.|http\.|uploadpack\.|receivepack\.|protocol\.|submodule\.|user\.)"
)


def file_effect(name: str, before: tuple[bytes, int] | None, text: str, mode: int) -> dict:
    return {
        "file": name,
        "previous_sha256": hashlib.sha256(before[0]).hexdigest() if before else None,
        "previous_mode": oct(before[1]) if before else None,
        "result_mode": oct(before[1] & 0o777 if before else mode),
        "new_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "new_text": text,
    }


def _sum(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _script(path: Path, text: str, before: tuple[bytes, int] | None) -> None:
    path = safeio.local(path.parent.parent, f"hooks/{path.name}")
    if safeio.snapshot(path) != before:
        raise Mistake(f"{path.name} changed after the plan was made. Left it alone")
    path.parent.mkdir(parents=True, exist_ok=True)
    safeio.write(path, text.encode(), 0o755)
    if os.name != "nt" and not os.access(path, os.X_OK):
        path.chmod(stat.S_IMODE(path.stat().st_mode) | stat.S_IXUSR)
