"""Write docs/settings.md from the table in schema.py. A test checks that it is up to date."""

from pathlib import Path

from repofiles.schema import CHECK_KEYS, GITHUB_ACTIONS, GITHUB_REPO, GITHUB_SECURITY, HOOK_KEYS, RESERVED, RULESET, SETTINGS

PAGE = Path(__file__).parent / "settings.md"


def cell(text: str) -> str:
    return text.replace("|", "\\|")


def text() -> str:
    out = [
        "# Every setting",
        "",
        "A profile is a folder with a `profile.toml`. Check inherited settings too. "
        "Merge conflicts and leftover gateway files can still be reported when a setting is absent. This page is written from the code by `docs/make_settings.py`.",
        "",
        "Tables add up when profiles are put together, lists get longer, and for everything else the later profile wins.",
        "",
    ]
    group = None
    for s in SETTINGS:
        head = s.key.split(".")[0] if "." in s.key else "checks" if s.key == "checks" else "profile"
        if head != group:
            group = head
            out += [f"## {head.capitalize() if head != 'ci' else 'CI'}", "", "| Setting | Kind | What it does | Used by |", "|---|---|---|---|"]
        out.append(f"| `{s.key}` | {s.kind} | {cell(s.about)} | {s.where} |")
        after = SETTINGS[SETTINGS.index(s) + 1 :][:1]
        if not after or (after[0].key.split(".")[0] if "." in after[0].key else after[0].key) != head and head != "profile" or head == "profile" and "." in after[0].key:
            out.append("")
    more = {
        "run": "The command, from the top of the repo",
        "when": "Any of `pre-commit`, `pre-push`, `ci`. The default is `ci`",
        "folder": "Run it in this folder",
        "minutes": "Time limit. The default is 10",
        "about": "A note for people and agents",
    }
    out += ["### One check", "", "```toml", "[checks.test]", 'run = "python -m pytest -q"', 'when = ["pre-push", "ci"]', "minutes = 5", "```", "", "| Setting | Kind | What it does |", "|---|---|---|"]
    out += [f"| `{k}` | {v} | {more[k]} |" for k, v in CHECK_KEYS.items()]
    hook = {
        "write": "`true`: the hook must be in the repo, and `apply` writes it. `false`: it must be gone, and `check` fails until you have taken it out. "
        "If omitted, the hook stays in place and `check` fails if any of its parts remain",
        "deny_tools": "Tools this program may not use at all. Exact names, in the program's own spelling",
    }
    out += [
        "",
        "### Agent hooks",
        "",
        "```toml",
        "[agents]",
        'keep_out = [".github/workflows/", "LICENSE"]',
        'after_edit = ["python-syntax"]',
        "",
        "[agents.hooks.copilot]",
        "write = true",
        'deny_tools = ["bash"]',
        "",
        "[agents.hooks.claude]",
        "write = true",
        "```",
        "",
        "These settings are the repofiles gateway. `agents.keep_out` holds for every agent program. `agents.after_edit` is not one program's either, but so far only the Copilot hook reads it. "
        "What belongs to one program has a table of its own under `agents.hooks`: `copilot` for [GitHub Copilot's agent](copilot.md), "
        "`claude` for Claude Code, `codex` for the Codex CLI and `gemini` for Gemini CLI. [What the hooks for those three cover, and what they don't](agents.md)",
        "",
        "| Setting | Kind | What it does |",
        "|---|---|---|",
    ]
    out += [f"| `{k}` | {v} | {hook[k]} |" for k, v in HOOK_KEYS.items()]
    out += ["", "Version 0.2.0 wrote these under `[copilot]`, as `generate_hooks`, `deny` and `after_edit`. That spelling still works and means the same."]
    out += [
        "",
        "### Rulesets",
        "",
        "```toml",
        "[github.rulesets.main]",
        'match = ["default"]',
        "pull_request = true",
        "approvals = 1",
        "block_force_push = true",
        "```",
        "",
        "| Setting | Kind | What it does |",
        "|---|---|---|",
    ]
    out += [f"| `{k}` | {v[0]} | {cell(v[1])} |" for k, v in RULESET.items()]
    out += [
        "",
        "### GitHub",
        "",
        "`github.repo` takes these, by GitHub's own names: " + ", ".join(f"`{k}`" for k in GITHUB_REPO) + ".",
        "",
        "It refuses `name`, `visibility`, `private`, `archived` and `default_branch`, so a profile can never publish, close or rename a repo.",
        "",
        "| `github.security` | What it does |",
        "|---|---|",
    ]
    out += [f"| `{k}` | {v} |" for k, v in GITHUB_SECURITY.items()]
    out += ["", "| `github.actions` | What it does |", "|---|---|"] + [f"| `{k}` | {v} |" for k, v in GITHUB_ACTIONS.items()]
    out += ["", "### Files you copy in", "", "These words are filled in: `{{repofiles.repo}}`, `{{repofiles.owner}}`, `{{repofiles.branch}}`, `{{repofiles.year}}`."]
    out += [
        "",
        "## Optional integrations",
        "",
        "The shared `agents` starter enables `AGENTS.md`. Set `claude = true` in `[agents]` only if you want a pointer in `CLAUDE.md` as well. Gateways have separate switches.",
        "",
        "The top-level name below is reserved for the method shown. Omitting it leaves approval off unless a parent profile enables it.",
        "",
        "| Table | Supported setting | Effect |",
        "|---|---|---|",
    ]
    out += [f'| `[{name}]` | `method = "webauthn"` | [One-use approval](arbiter.md) for supported actions. No model, MCP or timeout approval |' for name in RESERVED]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    PAGE.write_text(text(), "utf-8")
