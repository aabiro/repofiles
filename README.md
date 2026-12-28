# repofiles

[![PyPI version](https://img.shields.io/pypi/v/repofiles)](https://pypi.org/project/repofiles/)
[![Tests on main](https://img.shields.io/github/actions/workflow/status/aabiro/repofiles/ci.yml?branch=main&label=tests)](https://github.com/aabiro/repofiles/actions/workflows/ci.yml)
[![Python 3.11 or later](https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Faabiro%2Frepofiles%2Fmain%2Fpyproject.toml)](https://pypi.org/project/repofiles/)
[![License: MIT](https://img.shields.io/github/license/aabiro/repofiles)](https://github.com/aabiro/repofiles/blob/main/LICENSE)
[![Semantic Versioning 2.0.0](https://img.shields.io/badge/semver-2.0.0-blue)](https://semver.org)

![repofiles: dotfiles, but for your repos](https://raw.githubusercontent.com/aabiro/repofiles/main/.github/assets/og.png)

**Dotfiles set up your computer. Repofiles set up your repos, and tell your AI agents the rules.**

Set your Git preferences, commit rules, branch rules, code checks and GitHub settings once. Keep them in a private profile and reuse them across repositories. **Repofiles works without any coding agent.** You choose whether to write instructions, enable individual gateways or [require one-use passkey approval](docs/arbiter.md).

![A check finds a leaked key and missing setup, apply fixes the setup, and the next commit with a key in it is stopped](https://raw.githubusercontent.com/aabiro/repofiles/main/docs/demo.gif)

**Optional integrations.** Share your instructions in `AGENTS.md`. A [gateway](#the-repofiles-gateway) can refuse recognized edits to protected paths when a client invokes it and honors the result. Enable Claude Code, Codex, Gemini CLI or GitHub Copilot individually. The base installation needs none of them.

## Install

```bash
uv tool install repofiles
```

Or `pipx install repofiles`. The base tool needs Git and Python 3.11 or later. It has no third-party Python runtime dependencies. GitHub operations use `gh`. The optional `arbiter` extra adds WebAuthn verification for local Linux and macOS use.

## Try it

In any repo. The first command changes nothing:

```bash
repofiles check --profile solo   # what's wrong with this repo?
```

For a blank setup, start with [Make it yours](#make-it-yours). To try the optional `solo` rules instead, use a disposable clone first.

```bash
repofiles use solo
repofiles diff                   # what would change
repofiles apply                  # Git settings, hooks, starter files, agent rules
```

Read the plan before applying it. `apply` keeps existing user files when you turn off a gateway. It can add a block to your Markdown or an entry to existing JSON. Check the resulting Git diff, including new files. The tool keeps prior file contents under the Git common directory in `repofiles/before/`. `--force` permits some replacements. A plan can span several files and is not a transaction.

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

Start with `repofiles init` in a new settings directory. It creates `~/.repofiles/profiles/mine/profile.toml` and an empty `agents/project.md` beside it. The initial profile imports no starter rules. It installs no hooks and makes no changes to your repo. The built-in merge conflict check still runs.

If another tool already manages `~/.repofiles`, pick a separate directory before initialization. In a POSIX shell, set `export REPOFILES_HOME="$HOME/.repofiles-cli"`. Use the same setting in your editor, shells and Git processes. Keep your own settings private. Nothing here syncs or backs them up automatically.

1. Write your instructions in `profiles/mine/agents/project.md`.
2. In `profiles/mine/profile.toml`, set `write = true` under `[agents]` if you want them in `AGENTS.md`. Each gateway has its own switch.
3. In the repo, run `repofiles use mine` and `repofiles diff`. Inspect the plan, then run `repofiles apply` if it is right. Review and stage only the intended files.
4. Run `repofiles check` and `repofiles doctor --repo .` in the Git root. The latter checks local files and warns if you selected a child folder for Claude Code. It cannot see which hooks an agent has actually approved or run.

### Optional passkey approval

The `arbiter` name is reserved for an explicit choice in your TOML profile. The commented example in a new profile leaves it off. After trusted enrollment, use `[arbiter]` with `method = "webauthn"` to require a fresh decision for each supported operation. A refusal, timeout, missing listener or invalid response leaves that operation unapproved. There is no model or MCP fallback.

[Try one file, see the approval screens and read the limits](docs/arbiter.md). A process with your account's permissions may still change settings or files directly. Keep privileged access separate from agents.

### Optional starter profiles

For the previous starter, use `repofiles init --example` in a new directory. Existing profiles are left in place. Here is an optional example that imports starter rules and also uses your own page.

```toml
about = "The way I like my repos"
extends = ["base", "agents"]

[commits]
subject_max = 60

[checks.test]
run = "make test"
when = ["pre-push"]

[agents]
rules = ["project"]              # profiles/mine/agents/project.md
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
        │   └── project.md       your rules for AI agents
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
- The standard hook warns and allows a commit if Repofiles is missing. A generated guarded Git hook requires the selected installation and an assigned Arbiter profile. A custom hooks folder requires separate integration.
- If the clone has no assignment, the standard hook warns that no checks ran and allows the operation. If the assigned profile is missing or invalid, the operation stops. Confirm your assignment and the Git hooks with `repofiles doctor --repo .`.

## Rules for coding agents

The `agents`, `solo`, `team` and `open-source` starters share instructions through `AGENTS.md`. The blank profile leaves instruction writing off. Set `write = true` in `[agents]` to maintain a block in `AGENTS.md`. Repofiles preserves text outside that block.

To also add an `@AGENTS.md` pointer to `CLAUDE.md`, explicitly set `claude = true` under `[agents]`. Older starters did this automatically. Upgrading leaves an existing pointer or personal file alone. The pointer is text. It does not enable the Claude gateway. Each program has its own hook setting.

### The repofiles gateway

The standard gateway uses the path and tool rules in your profile. This example enables two clients. Leave out either table to skip that client in a new setup.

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
| Codex CLI | `codex` | A script in `.codex/hooks/`, and one entry in `.codex/hooks.json` | No | Opens the trusted project root and reviews the actual command in `/hooks` |
| Gemini CLI | `gemini` | A script in `.gemini/hooks/`, and one entry in `.gemini/settings.json` | Google's pages don't say | Reads the warning it shows for a new hook |

In the three JSON files, `apply` puts its one entry in place and leaves every other letter of yours as it is. `write` means the same for all four programs. With `true` the hook must be in the repo, and `apply` writes it. With `false` it must be gone: `apply` removes nothing, and `check` fails until you have taken it out. If `write` is missing, repofiles installs nothing and warns about an existing gateway. `check` fails while its parts remain without an explicit choice. The standard gateway considers recognized file calls. A shell command can still change a protected file. When enabled, [Arbiter](docs/arbiter.md) requires verified approval for eligible file calls and refuses unsupported tools, including the shell. A client that skips the hook is outside both controls.

Earlier **standard gateway** trials in December 2026 recorded one Linux run each for Claude Code 2.1.358, Codex CLI 0.179.0, Gemini CLI 0.72.1 and GitHub Copilot's command line program 1.0.126. Those trials did not exercise the new guarded hooks or prove cloud enforcement. A client may allow a call if it misses the hook, the interpreter fails to start, or a timeout occurs. More: [the Copilot hook](docs/copilot.md), [the other three](docs/agents.md).

`repofiles lock` protects the selected settings directory against accidental changes. The owner can undo a normal lock. `lock --hard` needs administrative privileges, which some machines grant without a password. Git metadata is excluded. A lock does not prevent another process with sufficient privileges from changing permissions. `repofiles doctor` reads the directory status without writing a probe file.

## GitHub settings

```bash
repofiles github                 # compare. Changes nothing
repofiles github --apply         # asks first
```

It covers merge settings, branch and tag rules, security, Actions, labels and topics. It uses the [GitHub CLI](https://cli.github.com), so it never sees your token. It cannot make a repo public, rename it, archive it or delete the repository. Updating a named ruleset can replace existing protections. Compare the entire rule before applying it.

A comparison returns 0 when the requested settings match, 1 when a complete plan has changes, and 2 when a required read fails or is incomplete. A failed read stops the whole plan, including `--apply --yes`. Repofiles checks the plan again before writing. Each GitHub CLI request has a 30-second limit.

A sequence of GitHub writes can stop halfway through. A lost response can mean GitHub made the change. Repofiles stops at the first refusal or uncertain response, reports which requests were skipped and does not retry the write. Check the actual repository and run `repofiles github` again with the same target before considering another apply. Keep your previous settings for recovery.

Rule availability depends on the repository's visibility and plan. The Git hooks still guard local operations when installed and active.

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
      - uses: aabiro/repofiles@04756945e18e491f954515cff5d6eee5925090ad # v0.4.1
        with:
          run: "false"
```

The example pins the published 0.4.1 action. It lacks the newer warning for an installed gateway with no `write` setting. Pin the reviewed release commit that matches your local checks when it is available.

The action runs `repofiles check --pack .github/repofiles.json`. It checks the files in the checkout against the packed settings. For example, a tracked file matching `files.forbidden` fails the check even when the author used the GitHub web editor.

`run: "false"` skips custom commands. Only use `run: "true"` with trusted inputs to also run commands marked for CI. Review changes to the pack and workflow themselves. To block merges when the job fails, make the `repofiles` status check required on the target branch.

### Which rules reach an agent?

| Where | What happens |
| --- | --- |
| In your clone | A coding agent that runs Git normally triggers the hooks you installed there. |
| In a cloud workspace | Commit `AGENTS.md` so agents that read it see your instructions. `agents.keep_out` asks them to check with you before editing a file. On its own it cannot block a write. Whether an agent honors a gateway depends on its runtime. The local Arbiter listener is unavailable in a separate cloud workspace. |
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

Choose a new path for each record. A record reports a result and cannot prove the checks actually ran. Verification rejects inconsistent results. To authenticate a record, supply both `--who` and `--signers`. Verification without them checks no signature. A signature identifies the signing key. It cannot establish who wrote the code or who approved release.

## What it can't do

- It can't force a rule on a change it never sees. Its hooks run only in a clone where someone ran `repofiles apply`. A teammate who hasn't, GitHub's website, and a bot or an agent that writes through GitHub's API (by way of an MCP server, for example) never run them. `git commit --no-verify` skips them even where they are installed. A rule that must hold for every change, such as no rewriting of `main`, review before merging or tests that pass, belongs in GitHub's rules (`repofiles github --apply`) and on the build server (`repofiles pack`).
- The search for passwords and keys finds common shapes only. For a full scan, use a tool made for it.
- GitHub settings are for GitHub. The rest works with any Git host.
- The base test workflow targets Linux, macOS and Windows. Windows needs Git for Windows. The POSIX lock and local Arbiter listener are unavailable there.

## License

MIT
