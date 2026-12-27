# repofiles

[![PyPI version](https://img.shields.io/pypi/v/repofiles)](https://pypi.org/project/repofiles/)
[![Tests on main](https://img.shields.io/github/actions/workflow/status/aabiro/repofiles/ci.yml?branch=main&label=tests)](https://github.com/aabiro/repofiles/actions/workflows/ci.yml)
[![Python 3.11 or later](https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Faabiro%2Frepofiles%2Fmain%2Fpyproject.toml)](https://pypi.org/project/repofiles/)
[![License: MIT](https://img.shields.io/github/license/aabiro/repofiles)](https://github.com/aabiro/repofiles/blob/main/LICENSE)
[![Semantic Versioning 2.0.0](https://img.shields.io/badge/semver-2.0.0-blue)](https://semver.org)

![repofiles: dotfiles, but for your repos](https://raw.githubusercontent.com/aabiro/repofiles/main/.github/assets/og.png)

**Dotfiles set up your computer. Repofiles set up your repos, and tell your AI agents the rules.**

Write down once how you like a repo to be: Git settings, commit messages, branches, code checks, GitHub settings, and the rules AI agents follow. Keep it in `~/.repofiles`. Use it everywhere.

![A check finds a leaked key and missing setup, apply fixes the setup, and the next commit with a key in it is stopped](https://raw.githubusercontent.com/aabiro/repofiles/main/docs/demo.gif)

**Rules that agents read, and a gateway that can refuse.** repofiles writes your rules into `AGENTS.md`. It can also write the repofiles gateway, a hook that an agent program asks before each tool call: for Claude Code, Codex, Gemini CLI and GitHub Copilot's agent. An edit to a path you protect is refused. [More below](#the-repofiles-gateway)

## Install

```bash
uv tool install repofiles
```

Or `pipx install repofiles`. It needs Python 3.11 and Git, and nothing else.

## Try it

In any repo. The first command changes nothing:

```bash
repofiles check --profile solo   # what's wrong with this repo?
```

Like what you see? Set it up:

```bash
repofiles use solo
repofiles diff                   # what would change
repofiles apply                  # Git settings, hooks, starter files, agent rules
```

`apply` never deletes, and never writes over a file you changed.

## Profiles

| Profile | For |
|---|---|
| `solo` | One person. Fast, but hard to lose work |
| `team` | Several people. Changes go through review |
| `open-source` | Public repos that strangers can use and help with |
| `python`, `node`, `website` | Add one for what the repo is |
| `strict` | Add it when a mistake would be serious |
| `base`, `agents`, `ci`, `conventional` | The parts the others are made of |

Put them together, language last: `repofiles use team python`.

## Make it yours

`repofiles init` makes `~/.repofiles` with a profile of your own:

```toml
about = "The way I like my repos"
extends = ["base", "agents"]

[commits]
subject_max = 60

[checks.test]
run = "make test"
when = ["pre-push"]

[agents]
rules = ["house-style"]          # profiles/mine/agents/house-style.md
keep_out = ["migrations/"]
```

Push that folder to a private repo. On your next computer: `repofiles init --from <its address>`.

```
~/.repofiles/                    your rules, in a Git repo of their own
├── repos.json                   which repo uses which profile
└── profiles/
    └── mine/                    one folder for each profile
        ├── profile.toml         the settings
        ├── agents/
        │   └── house-style.md   rules for AI agents
        └── files/
            └── ci.yml           starter files, such as a workflow
```

Only `profile.toml` has to be there. `repos.json` appears when you first run `repofiles use`, and `agents/` and `files/` are for when you want them.

[Every setting](docs/settings.md)

## Hooks

When a profile says `git.hooks = true`, as `base` does, `apply` puts three Git hooks in the clone you run it in:

| Hook | When Git runs it | What it checks |
|---|---|---|
| `pre-commit` | Before a commit is made | The files about to go in: forbidden files, size, passwords and keys, a merge left half done, and the email you commit with. Then your own commands marked `pre-commit` |
| `commit-msg` | When the message is written | The message, against your `commits` settings |
| `pre-push` | Before a push leaves your computer | Protected branches: no deleting, no rewriting, and no direct push if you say so. Branch and tag names. Every new commit. Then your own commands marked `pre-push` |

They live in `.git/hooks`, which Git never pushes. So each clone, on each computer, needs its own `repofiles apply`.

- A hook of your own is left alone. So is a hooks folder that another tool keeps (`core.hooksPath`). `apply` prints the one line to add there: `repofiles hook <name> "$@"`.
- On a computer without repofiles, the hook says that nothing was checked and lets the commit through.
- A repo with no profile is never held up.

## Rules for coding agents

`apply` keeps a block in `AGENTS.md`, which most coding agents read, and points `CLAUDE.md` to it. The Git rules, commands and limits in that block come from the same settings the hooks check. Change one setting, and the rule and the check change together. What you wrote in those files stays.

### The repofiles gateway

A rule in `AGENTS.md` asks. The gateway can refuse. It is a hook, written from the same profile, that the agent program asks before each tool call:

```toml
[agents]
keep_out = ["migrations/", "LICENSE"]

[agents.hooks.copilot]
write = true

[agents.hooks.claude]
write = true
deny_tools = ["WebFetch"]
```

`agents.keep_out` is one list for both: it is the "Ask before changing" part of `AGENTS.md`, and each hook refuses an edit to those paths. `deny_tools` names tools that one program may not use at all. Each program has a table of its own, and its hook is off until you switch it on.

| Program | Table | What `apply` writes | Runs in the vendor's cloud | What a developer does once |
|---|---|---|---|---|
| GitHub Copilot's agent | `copilot` | Two files in `.github/hooks/` | Yes | Merges the two files into the default branch. For its command line program: trusts the folder |
| Claude Code | `claude` | A script in `.claude/hooks/`, and one entry in `.claude/settings.json` | In a session on one repo | Accepts the workspace trust dialog |
| Codex CLI | `codex` | A script in `.codex/hooks/`, and one entry in `.codex/hooks.json` | No | Trusts the hook in `/hooks` |
| Gemini CLI | `gemini` | A script in `.gemini/hooks/`, and one entry in `.gemini/settings.json` | Google's pages don't say | Reads the warning it shows for a new hook |

In the three JSON files, `apply` puts its one entry in place and leaves every other letter of yours as it is. `write` means the same for all four programs. With `true` the hook must be in the repo, and `apply` writes it. With `false` it must be gone: `apply` removes nothing, and `check` fails until you have taken it out. Left out, repofiles leaves that program's hook alone. A hook judges the edits an agent makes with its file tools. A shell command can still change a protected file.

The hooks follow the vendors' documentation of December 2026. Each was tried once against the program itself, on Linux: Claude Code 2.1.358, Codex CLI 0.179.0, Gemini CLI 0.72.1 and GitHub Copilot's command line program 1.0.126. Copilot cloud agent was not tried. In Claude Code, Codex and Gemini CLI a hook that fails lets the call through. More: [the Copilot hook](docs/copilot.md), [the other three](docs/agents.md).

`repofiles lock` closes `~/.repofiles`, so an agent can't change your rules by accident. `lock --hard` needs your password to undo.

## GitHub settings

```bash
repofiles github                 # compare. Changes nothing
repofiles github --apply         # asks first
```

It covers merge settings, branch and tag rules, security, Actions, labels and topics. It uses the [GitHub CLI](https://cli.github.com), so it never sees your token. It can't make a repo public, rename it, archive it or delete anything.

On GitHub's free plan, branch rules only work in public repos. The Git hooks still guard your own pushes.

## On a build server

A commit made on GitHub never touches the hooks on your laptop. To check a pull request, give the runner a copy of your rules.

1. In a clone with a profile selected, run `repofiles pack`.
2. Review `.github/repofiles.json` for private settings and commands before committing it. Pack it again when the profile changes.
3. Save the example below as `.github/workflows/repofiles.yml`. If you already have a workflow, you can add the job there instead.

```yaml
name: Repository rules
on: pull_request

permissions:
  contents: read

jobs:
  repofiles:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          fetch-depth: 0
          persist-credentials: false
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0
        with:
          python-version: "3.13"
      - uses: aabiro/repofiles@1d735691e8cad5c554f2a440dbe6aba1de935f7b # v0.4.0
        with:
          run: "false"
```

The action runs `repofiles check --pack .github/repofiles.json`. It checks the files in the checkout against the packed settings. For example, a tracked file matching `files.forbidden` fails the check even when the author used the GitHub web editor.

`run: "false"` skips custom commands. Only use `run: "true"` with trusted inputs to also run commands marked for CI. Review changes to the pack and workflow themselves. To block merges when the job fails, make the `repofiles` status check required on the target branch.

### Which rules reach an agent?

| Where | What happens |
| --- | --- |
| In your clone | A coding agent that runs Git normally triggers the hooks you installed there. |
| In a cloud workspace | Commit `AGENTS.md` so agents that read it see your instructions. `agents.keep_out` asks them to check with you before editing a file. On its own it cannot block a write. With a hook switched on, GitHub Copilot's agent is refused. |
| On a pull request | The runner uses the committed pack. It skips local Git configuration and the generated `AGENTS.md` block comparison. A detached checkout also skips branch name checks. |

`github.actions.enabled` switches Actions for the whole repository. GitHub manages [Copilot cloud agent access](https://docs.github.com/en/copilot/how-tos/manage-your-account/manage-policies) separately. [Copilot hooks](https://docs.github.com/en/copilot/reference/hooks-reference) in `.github/hooks/` can deny tool calls during a session, and `repofiles apply` writes them when your profile [switches them on](docs/copilot.md). The Git hooks installed by `repofiles apply` live in `.git/hooks/` and stay in that clone.

## Share profiles

```bash
repofiles get https://github.com/someone/repofiles
repofiles use someone/web
```

A borrowed profile can't run anything until you say `repofiles trust someone/web`. If it changes, you're asked again.

## Fingerprints

Each set of rules has a fingerprint. `repofiles check --record result.json` writes which rules a commit was checked against, and what came out. No names, emails or code. `repofiles sign` signs it with your SSH key, and `repofiles verify` checks it.

This shows which rules were used and what the result was. It isn't a certificate, and it doesn't show who wrote the code.

## What it can't do

- It can't force a rule on a change it never sees. Its hooks run only in a clone where someone ran `repofiles apply`. A teammate who hasn't, GitHub's website, and a bot or an agent that writes through GitHub's API (by way of an MCP server, for example) never run them. `git commit --no-verify` skips them even where they are installed. A rule that must hold for every change, such as no rewriting of `main`, review before merging or tests that pass, belongs in GitHub's rules (`repofiles github --apply`) and on the build server (`repofiles pack`).
- The search for passwords and keys finds common shapes only. For a full scan, use a tool made for it.
- GitHub settings are for GitHub. The rest works with any Git host.
- It's new. The tests run on Linux, macOS and Windows. On Windows it needs Git for Windows, and `lock` isn't available there.

## License

MIT
