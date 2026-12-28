"""Every setting a profile can hold. The reference page is written from this table, so the two cannot disagree."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from typing import Any


class Mistake(Exception):
    """Something the person can fix. Shown as one line, without a traceback."""


@dataclass(frozen=True)
class Setting:
    key: str
    kind: str  # text, pattern, yes/no, number, list, patterns, table
    about: str
    where: str = "check"  # which commands act on it
    choices: tuple[str, ...] = ()


S = Setting
SETTINGS = [
    S("about", "text", "One line on what the profile is for", "-"),
    S("extends", "list", "Profiles to build on. Later ones win", "-"),
    S("replace", "list", "Lists to start afresh instead of adding to, such as `commits.types`", "-"),
    S("git.default_branch", "text", "The main branch", "check"),
    S("git.hooks", "yes/no", "Install the commit-msg, pre-commit and pre-push hooks", "apply"),
    S("git.config", "table", 'Git settings for this repo only, such as `"pull.rebase" = "true"`', "check, apply"),
    S("branches.protected", "list", "Branches the push rules guard. `*` works", "hooks"),
    S("branches.direct_push", "yes/no", "Allow pushing straight to a protected branch", "hooks"),
    S("branches.force_push", "yes/no", "Allow rewriting a protected branch", "hooks"),
    S("branches.name", "pattern", "What a branch name must look like", "check, hooks"),
    S("commits.style", "text", "`conventional` (feat: add login) or `free`", "check, hooks", ("conventional", "free")),
    S("commits.types", "list", "Allowed types for the conventional style", "check, hooks"),
    S("commits.scopes", "list", "Allowed scopes. Empty allows any", "check, hooks"),
    S("commits.subject_max", "number", "Longest first line, in characters", "check, hooks"),
    S("commits.no_final_period", "yes/no", "No full stop at the end of the first line", "check, hooks"),
    S("commits.body_required", "yes/no", "Ask for an explanation under the first line", "check, hooks"),
    S("commits.ticket", "pattern", "Something every message must mention, such as `[A-Z]+-\\d+`", "check, hooks"),
    S("commits.trailers", "list", "Lines every message must end with, such as `Reviewed-by`", "check, hooks"),
    S("commits.forbid", "patterns", "Patterns no message may contain", "check, hooks"),
    S("commits.signed", "yes/no", "Every commit is signed", "check, hooks"),
    S("commits.signoff", "yes/no", "Every message has a Signed-off-by line", "check, hooks"),
    S("commits.email", "pattern", "What the author's email must look like", "check, hooks"),
    S("files.required", "list", "Files that must exist. `A|B` accepts either", "check"),
    S("files.forbidden", "list", "Files that must not be committed", "check, hooks"),
    S("files.ignored", "list", "Files Git must ignore, such as `.env`", "check"),
    S("files.max_mb", "number", "Largest file, in megabytes", "check, hooks"),
    S("files.line_endings", "text", "`lf` or `any`", "check", ("lf", "any")),
    S("files.final_newline", "yes/no", "Text files end with a new line", "check"),
    S("files.copy", "table", 'Starter files to put in the repo: `"where" = "file in the profile\'s files folder"`', "apply"),
    S("readme.sections", "list", "Headings the README must have", "check"),
    S("secrets.scan", "yes/no", "Look for passwords and keys", "check, hooks"),
    S("secrets.allow", "patterns", "Patterns for lines that are safe, such as test keys", "check, hooks"),
    S("checks", "table", "Your own commands. See Checks below", "check --run, hooks"),
    S("agents.rules", "list", "Rule pages from the profile's `agents` folder", "agents, apply"),
    S("agents.write", "yes/no", "Keep a block of rules in AGENTS.md", "apply"),
    S("agents.claude", "yes/no", "Keep a CLAUDE.md that points to AGENTS.md", "apply"),
    S("agents.read_first", "list", "Pages an agent reads before it starts", "check, agents"),
    S("agents.keep_out", "list", "Paths to ask about in AGENTS.md, and to refuse in the hooks you switch on", "agents, apply, check"),
    S("agents.after_edit", "list", "What an agent hears back after an edit: `python-syntax`, `trailing-whitespace`. So far only the Copilot hook does this", "apply, check"),
    S("agents.hooks", "table", "Hooks an agent program asks before each tool call, one table for each program. See Agent hooks below", "apply, check"),
    S("agents.max_words", "number", "Longest AGENTS.md, in words", "check"),
    S("ci.workflows", "list", "Workflow files that must exist, such as `ci.yml`", "check"),
    S("ci.pinned_actions", "yes/no", "Actions are pinned to a full commit, not a tag", "check"),
    S("ci.permissions", "yes/no", "Every workflow says what it may do", "check"),
    S("ci.timeouts", "yes/no", "Every job has a time limit", "check"),
    S("ci.no_pull_request_target", "yes/no", "Never use `pull_request_target`, which hands secrets to strangers' code", "check"),
    S("deps.lockfile", "yes/no", "A lockfile is committed next to the package file", "check"),
    S("deps.updates", "yes/no", "Dependabot or Renovate is set up", "check"),
    S("releases.tag", "pattern", "What a release tag must look like", "check, hooks"),
    S("releases.changelog", "yes/no", "CHANGELOG.md mentions the latest tag", "check"),
    S("releases.signed_tags", "yes/no", "Release tags are signed", "check"),
    S("github.repo", "table", "Repo settings, by GitHub's own names. See GitHub below", "github"),
    S("github.topics", "list", "Topics", "github"),
    S("github.security", "table", "Security features to turn on or off", "github"),
    S("github.actions", "table", "What Actions may do", "github"),
    S("github.labels", "table", 'Labels: `"bug" = { color = "d73a4a", about = "..." }`', "github"),
    S("github.rulesets", "table", "Branch and tag rules. See Rulesets below", "github"),
]
BY_KEY = {s.key: s for s in SETTINGS}

CHECK_KEYS = {"run": "text", "when": "list", "folder": "text", "minutes": "number", "about": "text"}
WHEN = ("pre-commit", "pre-push", "ci")

# The settings in [agents] are not one program's. What belongs to one program sits in a table named after it,
# so a new program adds a table and changes nothing else. So far only the Copilot hook reads agents.after_edit.
PROGRAMS = ("copilot", "claude", "codex", "gemini")
HOOK_KEYS = {"write": "yes/no", "deny_tools": "list"}
AFTER_EDIT = ("python-syntax", "trailing-whitespace")
# Version 0.2.0 kept these under [copilot]. They still work and mean the same.
OLD_COPILOT = {"copilot.generate_hooks": "write", "copilot.deny": "deny_tools"}
# Reserved namespaces accept only their exact, implemented contract. Never interpret a missing field as permission.
RESERVED = ("arbiter",)

RULESET = {
    "target": ("text", "`branch` or `tag`"),
    "match": ("list", "Branches or tags. `default` means the main branch"),
    "pull_request": ("yes/no", "Changes need a pull request"),
    "approvals": ("number", "Approvals needed"),
    "code_owners": ("yes/no", "A code owner must approve"),
    "fresh_approvals": ("yes/no", "New commits cancel old approvals"),
    "last_push_approval": ("yes/no", "Someone else approves the last push"),
    "threads_resolved": ("yes/no", "Review comments must be resolved"),
    "merge_methods": ("list", "`merge`, `squash`, `rebase`"),
    "status_checks": ("list", "Checks that must pass"),
    "up_to_date": ("yes/no", "The branch must be up to date first"),
    "linear": ("yes/no", "No merge commits"),
    "signed": ("yes/no", "Commits must be signed"),
    "block_force_push": ("yes/no", "No rewriting history"),
    "block_delete": ("yes/no", "No deleting"),
    "block_create": ("yes/no", "Only people who may bypass can create one"),
    "block_update": ("yes/no", "Only people who may bypass can change one"),
    "admins_bypass": ("yes/no", "Repo admins can go around this rule"),
    "on": ("yes/no", "Off keeps the rule saved but not enforced"),
}

GITHUB_REPO = {
    "description": str,
    "homepage": str,
    "has_issues": bool,
    "has_projects": bool,
    "has_wiki": bool,
    "has_discussions": bool,
    "is_template": bool,
    "allow_squash_merge": bool,
    "allow_merge_commit": bool,
    "allow_rebase_merge": bool,
    "allow_auto_merge": bool,
    "delete_branch_on_merge": bool,
    "allow_update_branch": bool,
    "squash_merge_commit_title": str,
    "squash_merge_commit_message": str,
    "merge_commit_title": str,
    "merge_commit_message": str,
    "allow_forking": bool,
    "web_commit_signoff_required": bool,
}
# Left out on purpose: name, visibility, private, archived, default_branch. A shared profile must never publish or close a repo.

GITHUB_SECURITY = {
    "secret_scanning": "Find keys that were pushed",
    "secret_scanning_push_protection": "Stop keys before they are pushed",
    "dependabot_alerts": "Warn about unsafe packages",
    "dependabot_fixes": "Open pull requests that fix them",
    "private_vulnerability_reporting": "Let people report a problem in private",
}
GITHUB_ACTIONS = {
    "enabled": "Actions can run",
    "allowed_actions": "`all`, `local_only` or `selected`",
    "sha_pinning_required": "Actions must be pinned to a full commit",
    "default_workflow_permissions": "`read` or `write`",
    "can_approve_pull_request_reviews": "Actions can approve pull requests",
}


def _is(kind: str, value: Any) -> bool:
    if kind in ("text", "pattern"):
        return isinstance(value, str)
    if kind == "yes/no":
        return isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind in ("list", "patterns"):
        return isinstance(value, list) and all(isinstance(v, str) for v in value)
    return isinstance(value, dict)


def _regex(key: str, text: str) -> None:
    try:
        re.compile(text)
    except re.error as e:
        raise Mistake(f"{key}: {text!r} is not a valid pattern ({e})") from None


def _unknown(where: str, key: str, known: Any) -> Mistake:
    near = difflib.get_close_matches(key, list(known), 1)
    return Mistake(f"{where}: no setting called {key!r}" + (f". Did you mean {near[0]!r}?" if near else ""))


def flat(data: dict[str, Any]) -> dict[str, Any]:
    """{'git': {'hooks': True}} -> {'git.hooks': True}, stopping at settings that are tables."""
    out: dict[str, Any] = {}
    groups = {k.split(".")[0] for k in BY_KEY if "." in k} | {"copilot"}
    for key, value in data.items():
        if key in groups and isinstance(value, dict):
            out.update({f"{key}.{k}": v for k, v in value.items()})
        else:
            out[key] = value
    return out


def _renamed(out: dict[str, Any], where: str) -> None:
    """Read the [copilot] table of version 0.2.0 as the settings it became. A profile says each thing once."""
    if "copilot.after_edit" in out:
        if "agents.after_edit" in out:
            raise Mistake(f"{where}: copilot.after_edit is now agents.after_edit. Say it once")
        out["agents.after_edit"] = out.pop("copilot.after_edit")
    for old, new in OLD_COPILOT.items():
        if old not in out:
            continue
        hooks = out.get("agents.hooks", {})
        mine = hooks.get("copilot", {}) if isinstance(hooks, dict) else None
        if not isinstance(mine, dict):
            raise Mistake(f"{where}: agents.hooks should be a table with a table for copilot in it")
        if new in mine:
            raise Mistake(f"{where}: {old} is now {new} under [agents.hooks.copilot]. Say it once")
        out["agents.hooks"] = hooks | {"copilot": mine | {new: out.pop(old)}}
    if isinstance(out.get("replace"), list):
        for old in OLD_COPILOT:
            if old in out["replace"]:
                raise Mistake(f"{where}: replace names {old}, which is now part of agents.hooks. Name agents.hooks instead")
        out["replace"] = ["agents.after_edit" if key == "copilot.after_edit" else key for key in out["replace"]]


def validate(data: dict[str, Any], where: str) -> dict[str, Any]:
    out = flat(data)
    if "copilot.protected" in out:
        raise Mistake(f"{where}: move copilot.protected entries to agents.keep_out and keep any paths already listed there")
    _renamed(out, where)
    for key, value in out.items():
        if key == "arbiter" and value == {"method": "webauthn"}:
            continue
        if key.split(".")[0] in RESERVED:
            raise Mistake(f'{where}: arbiter is reserved for the exact table [arbiter] with method = "webauthn"')
        if key not in BY_KEY:
            raise _unknown(where, key, BY_KEY)
        s = BY_KEY[key]
        if not _is(s.kind, value):
            raise Mistake(f"{where}: {key} should be a {s.kind}, not {value!r}")
        if s.choices and value not in s.choices:
            raise Mistake(f"{where}: {key} is one of {', '.join(s.choices)}, not {value!r}")
        for text in [value] if s.kind == "pattern" else value if s.kind == "patterns" else []:
            _regex(f"{where}: {key}", text)
    for check in out.get("agents.after_edit", []):
        if check not in AFTER_EDIT:
            raise Mistake(f"{where}: agents.after_edit takes {' or '.join(AFTER_EDIT)}")
    for name, hook in out.get("agents.hooks", {}).items():
        at = f"{where}: agents.hooks.{name}"
        if name not in PROGRAMS:
            raise Mistake(f"{where}: agents.hooks can write hooks for {', '.join(PROGRAMS)}, not for {name!r}")
        if not isinstance(hook, dict):
            raise Mistake(f"{at} should be a table")
        for k, v in hook.items():
            if k not in HOOK_KEYS:
                raise Mistake(f"{at} takes {' and '.join(HOOK_KEYS)}, not {k!r}")
            if not _is(HOOK_KEYS[k], v):
                raise Mistake(f"{at}.{k} should be a {HOOK_KEYS[k]}")
        for tool in hook.get("deny_tools", []):
            if not tool or re.search(r"[\s*?\x00]", tool):
                raise Mistake(f"{at}.deny_tools needs exact tool names")
    for name, c in out.get("checks", {}).items():
        at = f"{where}: checks.{name}"
        if not isinstance(c, dict) or not isinstance(c.get("run"), str):
            raise Mistake(f"{at} needs a run command")
        for k, v in c.items():
            if k not in CHECK_KEYS:
                raise _unknown(at, k, CHECK_KEYS)
            if not _is(CHECK_KEYS[k], v):
                raise Mistake(f"{at}.{k} should be a {CHECK_KEYS[k]}")
        for w in c.get("when", []):
            if w not in WHEN:
                raise Mistake(f"{at}.when is any of {', '.join(WHEN)}, not {w!r}")
    for name, rule in out.get("github.rulesets", {}).items():
        at = f"{where}: github.rulesets.{name}"
        if not isinstance(rule, dict):
            raise Mistake(f"{at} should be a table")
        for k, v in rule.items():
            if k not in RULESET:
                raise _unknown(at, k, RULESET)
            if not _is(RULESET[k][0], v):
                raise Mistake(f"{at}.{k} should be a {RULESET[k][0]}")
    for k, v in out.get("github.repo", {}).items():
        if k in ("name", "visibility", "private", "archived", "default_branch"):
            raise Mistake(f"{where}: a profile can't change {k}. Do that on GitHub, so nobody publishes or closes a repo by accident")
        if k not in GITHUB_REPO:
            raise _unknown(f"{where}: github.repo", k, GITHUB_REPO)
        if not isinstance(v, GITHUB_REPO[k]):
            raise Mistake(f"{where}: github.repo.{k} should be {GITHUB_REPO[k].__name__}")
    for group, known in (("github.security", GITHUB_SECURITY), ("github.actions", GITHUB_ACTIONS)):
        for k in out.get(group, {}):
            if k not in known:
                raise _unknown(f"{where}: {group}", k, known)
    return out
