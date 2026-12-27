"""Set a repo up from its profile. It never deletes, and it never writes over something you changed."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from repofiles.hooks import HOOKS, MARK, script
from repofiles.profile import Profile
from repofiles.repo import Repo
from repofiles.schema import Mistake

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


def copilot_files(p: Profile) -> dict[str, str]:
    hook = hook_for(p, "copilot")
    if not hook.get("write"):
        return {}
    # Validate only after inheritance and only for profiles that request hooks.
    protected = p.get("agents.keep_out", [])
    for path in protected:
        if re.search(r"[\\:\x00]", path) or any(part in ("", ".", "..") for part in path.removesuffix("/").split("/")):
            raise Mistake("Copilot hooks need repo-relative paths in agents.keep_out")
    policy = {"protected": protected, "deny": hook.get("deny_tools", []), "after_edit": p.get("agents.after_edit", [])}
    env = {"REPOFILES_COPILOT": json.dumps(policy, sort_keys=True)}
    hooks = {}
    if policy["deny"] or policy["protected"]:
        hooks["preToolUse"] = [{"type": "command", "bash": f"python3 -I {COPILOT_SCRIPT} pre", "timeoutSec": 10, "env": env}]
    if policy["after_edit"]:
        hooks["postToolUse"] = [{"type": "command", "bash": f"python3 -I {COPILOT_SCRIPT} post", "timeoutSec": 10, "env": env}]
    if not hooks:
        raise Mistake("Set agents.keep_out, agents.after_edit or deny_tools under [agents.hooks.copilot] before generating hooks")
    return {
        COPILOT_SCRIPT: Path(__file__).with_name("copilot_hook.py").read_text("utf-8"),
        COPILOT_CONFIG: json.dumps({"version": 1, "hooks": hooks}, indent=2) + "\n",
    }


class Setup:
    def __init__(self, p: Profile, repo: Repo, force: bool = False):
        self.p, self.repo, self.force = p, repo, force
        self.book = repo.common / "repofiles" / "written.json"
        self.wrote: dict[str, str] = json.loads(self.book.read_text("utf-8")) if self.book.is_file() else {}
        self.backup = repo.common / "repofiles" / "before" / time.strftime("%Y-%m-%d-%H%M%S")

    # Files

    def inside(self, name: str) -> Path:
        """A path in the repo. Not outside it, not in .git, and not through a link that leads away."""
        path = self.repo.root / name
        root = self.repo.root.resolve()
        real = path.parent.resolve() / path.name
        if Path(name).is_absolute() or not real.is_relative_to(root) or ".git" in real.relative_to(root).parts or path.is_symlink():
            raise Mistake(f"files.copy: {name} isn't a safe place to write")
        return path

    def save(self, name: str, text: str, mode: int = 0o644) -> Callable[[], None]:
        def do() -> None:
            path = self.inside(name)
            if path.exists():
                self.backup.mkdir(parents=True, exist_ok=True)
                (self.backup / name.replace("/", "__")).write_bytes(path.read_bytes())
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, "utf-8", newline="\n")
            path.chmod(mode)
            self.wrote[name] = _sum(text)
            self.book.parent.mkdir(parents=True, exist_ok=True)
            self.book.write_text(json.dumps(self.wrote, indent=2, sort_keys=True), "utf-8")

        return do

    def fill(self, text: str) -> str:
        host, _, name = self.repo.key.rpartition("/")
        owner = host.rpartition("/")[2] if "/" in host and self.repo.remote else ""
        words = {"repo": name, "owner": owner, "year": time.strftime("%Y"), "branch": self.p.get("git.default_branch", "main")}
        return re.sub(r"\{\{repofiles\.(\w+)\}\}", lambda m: words.get(m[1], m[0]), text)

    def copies(self) -> list[Step]:
        out = []
        for name, source in self.p.get("files.copy", {}).items():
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
            now = path.read_text("utf-8") if path.exists() else ""
            if START in now and END in now:
                text = now[: now.index(START)] + block + now[now.index(END) + len(END) :]
            elif START in now or END in now:
                raise Mistake("AGENTS.md has half a repofiles block. Remove the start or end line, then run this again")
            else:
                text = (now.rstrip() + "\n\n" if now.strip() else "") + block + "\n"
            if text != now:
                out.append(Step("Update the rules in AGENTS.md" if START in now else "Add rules to AGENTS.md", self.save("AGENTS.md", text)))
        if self.p.get("agents.claude"):
            path = self.inside("CLAUDE.md")
            now = path.read_text("utf-8") if path.exists() else ""
            if not re.search(r"(?m)^@AGENTS\.md\s*$", now):
                text = "@AGENTS.md\n" + ("\n" + now if now.strip() else "")
                out.append(Step("Point CLAUDE.md to AGENTS.md", self.save("CLAUDE.md", text)))
        return out

    def copilot(self) -> list[Step]:
        if hook_for(self.p, "copilot").get("write") is False and self.inside(COPILOT_CONFIG).exists():
            return [Step(f"Review and remove {COPILOT_CONFIG} to disable existing Copilot hooks")]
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

    # Git

    def config(self) -> list[Step]:
        out = []
        for key, value in self.p.get("git.config", {}).items():
            if not re.fullmatch(r"[A-Za-z][\w-]*(\.[^\n=]+)?\.[A-Za-z][\w-]*", key) or RISKY.match(key):
                raise Mistake(f"git.config: {key} can run programs or isn't a setting. Set it yourself if you want it")
            if self.repo.git("config", "--local", "--get", key, ok=(0, 1)).strip() != str(value):
                out.append(Step(f"Set {key} = {value}", lambda k=key, v=value: self.repo.git("config", "--local", k, str(v)) and None))
        return out

    def hooks(self) -> list[Step]:
        if not self.p.get("git.hooks"):
            return []
        if own := self.repo.git("config", "--get", "core.hooksPath", ok=(0, 1)).strip():
            return [Step(f'Left the hooks alone: another tool keeps them in {own}. Add `repofiles hook <name> "$@"` there')]
        out = []
        for name in HOOKS:
            path, text = self.repo.common / "hooks" / name, script(name)
            if path.exists() and MARK not in path.read_text("utf-8", "replace"):
                out.append(Step(f'Left your {name} hook alone. Add this line to it: repofiles hook {name} "$@"'))
            elif not path.exists() or path.read_text("utf-8") != text:
                out.append(Step(f"Install the {name} hook", lambda q=path, t=text: _script(q, t)))
        return out

    def steps(self) -> list[Step]:
        return self.config() + self.hooks() + self.copilot() + self.copies() + self.agents()


# Git settings that name a program to run. A shared profile must not plant one.
RISKY = re.compile(
    r"(?i)(alias\.|core\.(hookspath|fsmonitor|sshcommand|editor|pager|askpass|gitproxy|attributesfile|excludesfile|worktree)|credential\.|filter\.|include(if)?\.|url\."
    r"|diff\..*(command|textconv|external)|diff\.external|merge\..*\.driver|mergetool\.|difftool\.|gpg\.(.*\.)?program|sequence\.editor|pager\.|remote\.|http\.|uploadpack\.|receivepack\.|protocol\.|submodule\.|user\.)"
)


def _sum(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _script(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, "utf-8", newline="\n")
    path.chmod(0o755)
