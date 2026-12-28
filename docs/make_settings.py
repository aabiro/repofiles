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
        "write": "`true` requires Arbiter and verified approval to install the gateway. With `false`, remove it yourself. `check` fails until it is gone. "
        "If omitted, the hook stays in place and `check` fails if any of its parts remain",
        "deny_tools": "Tools this program may not use at all. Exact names, in the program's own spelling",
    }
    out += [
        "",
        "### Agent hooks",
        "",
        "Every enabled gateway requires a fresh [Arbiter](arbiter.md) decision per eligible action. The base CLI works with no gateway. "
        "A profile can serve any number of repos, and one repo can select several profiles. Check the combined settings with `repofiles show`.",
        "",
        "```toml",
        "[arbiter]",
        'method = "webauthn"',
        "",
        "[agents]",
        'keep_out = [".github/workflows/", "LICENSE"]',
        "",
        "[agents.hooks.codex]",
        "write = true",
        "```",
        "",
        "This example enables only the Codex gateway. `agents.keep_out` applies across clients. Only Copilot currently uses `agents.after_edit`. "
        "Set a separate table under `agents.hooks` for each client. Use `codex` for Codex CLI, `claude` for Claude Code, "
        "`gemini` for Gemini CLI and `copilot` for [GitHub Copilot](copilot.md). [Check what each CLI hook covers](agents.md).",
        "",
        "| Setting | Kind | What it does |",
        "|---|---|---|",
    ]
    out += [f"| `{k}` | {v} | {hook[k]} |" for k, v in HOOK_KEYS.items()]
    out += ["", "Version 0.2.0 wrote these under `[copilot]`, as `generate_hooks`, `deny` and `after_edit`. Repofiles still reads that spelling. Enabling a gateway also requires Arbiter."]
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
    out += [
        "",
        "### Files you copy in",
        "",
        "Gateway scripts and their registration files are reserved. Use `agents.hooks` to manage them.",
        "",
        "These words are filled in: `{{repofiles.repo}}`, `{{repofiles.owner}}`, `{{repofiles.branch}}`, `{{repofiles.year}}`.",
    ]
    out += [
        "",
        "## Optional integrations",
        "",
        "The shared `agents` starter enables `AGENTS.md`. Codex reads it directly. Set `claude = true` in `[agents]` only to add an import in `CLAUDE.md`. Gateways have separate switches.",
        "",
        "Use the top-level table below once, directly or by inheritance. Without it, the profile can only be used with all gateways off.",
        "",
        "| Table | Supported setting | Effect |",
        "|---|---|---|",
    ]
    out += [f'| `[{name}]` | `method = "webauthn"` | [One-use approval](arbiter.md) for supported actions. No model, MCP or timeout approval |' for name in RESERVED]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    PAGE.write_text(text(), "utf-8")
