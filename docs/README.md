# repofiles handbook

**Dotfiles for your Git repos.** This guide covers repofiles 0.5.0. The base tool works locally. It needs Git and Python 3.11 or later. Every agent integration is optional.

| I want to… | Start here |
|---|---|
| Try a check without changing a repo | [Install](#install) and run `repofiles check --profile solo` |
| Keep a file out of commits across projects | [Set up your first repo](#set-up-your-first-repo) and [check the hooks](#hooks) |
| Write my own rules | [Profiles](#profiles) and [every setting](settings.md) |
| Give agents the same instructions | [Shared instructions](#give-your-agents-the-same-instructions) and [what clients load](#rules-for-coding-agents) |
| Require approval for a tool call | [Gateway](#the-repofiles-gateway), [Arbiter](arbiter.md) and [limits](#security-and-human-approval) |
| Bring an old gateway up to date | [Pause the client and review the upgrade](arbiter.md#upgrade-an-existing-gateway) |
| Check a pull request or GitHub settings | [CI](#on-a-build-server) and [GitHub settings](#github-settings) |
| Understand the result of a failed operation | [Troubleshooting](#troubleshooting) and [records](#fingerprints) |

[Codex, Claude Code and Gemini CLI](agents.md) · [GitHub Copilot](copilot.md) · [Release](https://github.com/aabiro/repofiles/releases/tag/v0.5.0) · [PyPI](https://pypi.org/project/repofiles/0.5.0/)

## Install

Choose **one** method. The base CLI needs Git and Python 3.11 or later and has no third-party Python runtime dependencies. GitHub operations use `gh`.

| If you want | Run |
|---|---|
| A standalone command with [uv](https://docs.astral.sh/uv/guides/tools/) | `uv tool install repofiles` |
| A standalone command with [pipx](https://pipx.pypa.io/stable/) | `pipx install repofiles` |
| An install in an [active virtual environment](https://packaging.python.org/en/latest/guides/installing-using-pip-and-virtual-environments/) with pip | `python -m pip install repofiles` |

Run `repofiles --version` in the terminal you’ll use. A new install normally gets the latest available release from PyPI. An older installation can still be first on your path.

**Planning to use a gateway?** Start with a dedicated virtual environment on Linux or macOS. You can install the CLI and Arbiter together there. Use this in place of the base install above.

```bash
python -m pip install "repofiles[arbiter]==0.5.0"
python3 -I -c "import repofiles, fido2; print(repofiles.__version__)"
```

Run the second command in the environment your client uses. It must print `0.5.0`. The generated hooks call `python3`. A standalone tool installed by uv or pipx can work in your terminal while the client’s Python cannot see those packages. Start the client from the activated environment and check again before trusting the hook.

[Try one file in a disposable repo](arbiter.md#try-one-file-without-any-agent). [Read the upgrade steps](arbiter.md#upgrade-an-existing-gateway) before starting a client with an older gateway installed.

To try a starter without changing the repo, run `repofiles check --profile solo`. Use a disposable clone to try applying a starter. Inspect the resulting Git diff, including new files. Prior managed contents go under `repofiles/before/` in the Git common directory. A plan can span several files and is not a transaction.

## Set up your first repo

Your **project** is what you’re building. A **repo** holds the files and Git history for all or part of that project. A **profile** is a reusable collection of Git settings, checks and instructions you choose.

Say you’re building a website and a command-line tool. Each has its own repo. You want to keep `.env` out of commits in both. Put that rule in one profile and use it in both repos. You can reuse the profile in as many projects as you like, or give each repo its own settings.

That same profile can give your [coding agents](#give-your-agents-the-same-instructions) a place to start. When you apply it, repofiles can put your test command, files to leave alone and decisions that need your permission in each repo’s `AGENTS.md`.

**1. Create your settings once.** If another tool uses `~/.repofiles`, [pick a separate settings folder](#make-it-yours) first.

```bash
repofiles init
```

**2. Add a rule.** Open `~/.repofiles/profiles/mine/profile.toml`, or the path printed by `init`. Add these two tables to the new profile to install local Git hooks and keep `.env` out of commits.

```toml
[git]
hooks = true

[files]
forbidden = [".env"]
```

**3. Select the profile in your project’s Git repo.** Open the root of your first repo and preview what repofiles would change.

```bash
repofiles use mine
repofiles diff
```

If the plan looks right, apply it and verify the setup in that clone.

```bash
repofiles apply
repofiles doctor --repo .
repofiles check
```

With the hooks installed and active, Git stops a normal commit if you’ve staged `.env` to add or update it. Existing hooks are left for you to integrate. If the file is already tracked, `check` reports it. Repofiles leaves your file and Git history alone.

**For your second repo, repeat step 3.** You only need to write the rule once. To update the setup later, edit the profile and run `repofiles diff` and `repofiles apply` again in each clone.

| Where | What goes there |
|---|---|
| `~/.repofiles/profiles/mine/profile.toml` | Your editable settings. `mine` is the name of the profile created by `repofiles init`. |
| `~/.repofiles/repos.json` | The list of repos and the profiles you selected with `repofiles use`. Repofiles maintains it for you. |
| `AGENTS.md` in a project’s repo | Your instructions for coding agents. [Try it with Codex](#give-your-agents-the-same-instructions). |
| `.github/repofiles.json` in a project’s repo | An optional snapshot for CI. Run `repofiles pack` and inspect it before committing. |

The base CLI works locally without a coding agent or GitHub Actions.

[Write agent instructions](#give-your-agents-the-same-instructions) · [Profiles](#profiles) · [Agent gateways](#the-repofiles-gateway) · [Security](#security-and-human-approval)

### Preview, apply and verify

`repofiles use` saves the selection in your settings. `repofiles diff` previews repo changes. `repofiles apply` writes the applicable plan. It does not commit your work. Inspect all changes, including files Git has never tracked.

```bash
git status --short
git diff
git diff --cached
```

Review new files separately. Backups of replaced managed content live under `repofiles/before/` in the Git common directory. They do not cover every change you could make to the repo. Keep your own recovery copy. If a step fails, inspect the resulting state before repeating the operation.

When a profile enables Arbiter, review the listener request too. A verified response can still be followed by a refusal if the plan changed. Check the terminal, the actual files and the active hook path.

## Profiles

| Profile | For |
|---|---|
| `solo` | One person. Fast, but hard to lose work |
| `team` | Several people. Changes go through review |
| `open-source` | Public repos that strangers can use and help with |
| `python`, `node`, `website` | Add one for what the repo is |
| `strict` | Add it when a mistake would be serious |
| `base`, `agents`, `ci`, `conventional` | The parts the others are made of |

One repo can also use more than one profile. For example, `repofiles use team python` combines the team rules with the Python settings in the current repo. Use `repofiles show` to inspect the result before applying it.

## Make it yours

Start with `repofiles init` in a new settings directory. It creates `~/.repofiles/profiles/mine/profile.toml` and an empty `agents/project.md` beside it. The initial profile imports no starter rules. It installs no hooks and makes no changes to your repo. The built-in merge conflict check still runs.

If another tool already manages `~/.repofiles`, pick a separate directory before initialization. In a POSIX shell, set `export REPOFILES_HOME="$HOME/.repofiles-cli"`. Use the same setting in your editor, shells and Git processes. Keep your own settings private. Nothing here syncs or backs them up automatically.

Follow the [setup steps](#set-up-your-first-repo) to select your profile in each repo. [Add your instructions](#give-your-agents-the-same-instructions) if you work with coding agents. Review and stage only what you intend to share. Run `repofiles doctor --repo .` from the Git root to check local files. Only the client can tell you which hooks it has approved or run.

### When you need Arbiter

You can use the base CLI without Arbiter. You can also use Arbiter without any coding agent. When you enable a gateway, the profile must select `[arbiter]` with `method = "webauthn"`. This setting also protects supported CLI operations in the same profile. The commented example in a new profile leaves it off.

[Try one file, see the approval screens and read the limits](arbiter.md). A process with your account's permissions may still change settings or files directly. Keep privileged access separate from agents.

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

You can keep that folder in a private repo and use `repofiles init --from <its address>` on your next computer.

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

[Every setting](settings.md)

## Hooks

When a profile says `git.hooks = true`, as `base` does, `apply` puts three Git hooks in the current clone.

| Hook | When Git runs it | What it checks |
|---|---|---|
| `pre-commit` | Before a commit is made | The files about to go in: forbidden files, size, passwords and keys, a merge left half done, and the email you commit with. Then your own commands marked `pre-commit` |
| `commit-msg` | When the message is written | The message, against your `commits` settings |
| `pre-push` | Before a push leaves your computer | Protected branches: no deleting, no rewriting, and no direct push if you say so. Branch and tag names. Every new commit. Then your own commands marked `pre-push` |

They live in `.git/hooks`, which Git never pushes. So each clone, on each computer, needs its own `repofiles apply`.

- Repofiles leaves your own hooks and an existing `core.hooksPath` alone. With an ordinary profile, `apply` prints an integration command. With Arbiter enabled, a custom hook stops the plan for manual review.
- The standard hook warns and allows a commit if repofiles is missing. A generated guarded Git hook requires the selected installation and an assigned Arbiter profile. A custom hooks folder requires separate integration.
- If the clone has no assignment, the standard hook warns that no checks ran and allows the operation. If the assigned profile is missing or invalid, the operation stops. Confirm your assignment and the Git hooks with `repofiles doctor --repo .`.

## Give your agents the same instructions

**Write your instructions once. Take them to every repo.** Tell your agents which tests to run, what to leave alone and when to stop and ask you.

Try it with [Codex](https://developers.openai.com/codex/guides/agents-md/). You can [sign in with ChatGPT](https://developers.openai.com/codex/auth/) to work on your local repo. Codex reads `AGENTS.md` directly. You can use these instructions with the gateway switched off.

Put your instructions in `~/.repofiles/profiles/mine/agents/project.md`. Repofiles creates this blank page when you run `repofiles init`. Use your own words. For a Python project, you could start here.

```markdown
## How we work

- Run `python -m pytest -q` before proposing a change.
- Ask me before adding a dependency.
- Tell me which tests passed, which failed and which you couldn’t run.
```

In `~/.repofiles/profiles/mine/profile.toml`, edit the **existing** `[agents]` table. Keep your other settings.

```toml
[agents]
write = true
rules = ["project"]
keep_out = ["migrations/"]
```

In each repo using `mine`, run `repofiles diff`. If the plan is right, run `repofiles apply`. Open `AGENTS.md` at the repo root. You’ll see your instructions and **Ask before changing** with `migrations/` underneath.

Repofiles maintains its own section and preserves the text you wrote outside it. To change the instructions across your repos, edit the source page in your profile. Preview and apply the update in each repo, then run `repofiles check`.

**Already have an `MCP.md` guide?** Add `read_first = ["MCP.md"]` under `[agents]` in the profile. Repofiles links that page under **Read first** and reports a missing page when you run `repofiles check`. You supply the file. Use it to explain which tools your agents may call and when they should ask you first. A link points the agent to the guide. Put any rule you want in the initial instructions directly in your profile’s `project.md`. Keep secrets out of pages you share.

**Check what reached Codex.** Start a fresh session in the project root. Ask, “Which instructions did you load, what test command should you run, and which paths need my permission?” Compare the answer with the file and watch the actual behavior. An `AGENTS.override.md` file takes precedence over `AGENTS.md` in the same directory. [See how to check the instructions locally](agents.md#check-which-instructions-codex-loads).

Markdown gives the agent instructions. A [gateway](#the-repofiles-gateway) can refuse a tool call when the client sends it through and respects the result.

## Rules for coding agents

The blank profile leaves instruction writing off. The `agents`, `solo`, `team` and `open-source` starters already include shared instructions. [Write your own](#give-your-agents-the-same-instructions) and use `repofiles check` with your local profile to see whether the generated section is up to date.

| Client | Where it looks |
|---|---|
| [Codex](https://developers.openai.com/codex/guides/agents-md/) | Reads `AGENTS.md`. More specific instructions can apply in a subfolder. |
| [Claude Code](https://code.claude.com/docs/en/memory) | To add an explicit `@AGENTS.md` import to `CLAUDE.md`, set `claude = true` in `[agents]`. That import is optional. Other text stays in place. |
| [GitHub Copilot](https://docs.github.com/en/copilot/concepts/prompting/response-customization) | Some features read `AGENTS.md`. Support varies across clients and features. Check which instruction files your setup uses. |
| [Gemini CLI](https://geminicli.com/docs/cli/gemini-md/) | Looks for `GEMINI.md` by default. You can include `AGENTS.md` in the client’s `context.fileName` setting. |

Repofiles doesn’t automatically create `GEMINI.md`, `MCP.md` or `.github/copilot-instructions.md`. You can maintain your own pages and link them with `agents.read_first`. [MCP](https://modelcontextprotocol.io/specification/latest/architecture) connects clients to tools, resources and prompts. Connecting an MCP server doesn’t automatically load a Markdown file, install a gateway or grant permission.

Upgrading leaves existing instruction files and imports in place. Each gateway has its own switch.

### The repofiles gateway

**Every gateway is off by default. Every gateway you enable requires Arbiter.** The same rule applies to Codex, Claude Code, Gemini CLI and GitHub Copilot. Start with a trusted local test repo and [enroll a passkey](arbiter.md#try-one-file-without-any-agent). Keep agents out of the setup process.

To add just the [Codex CLI gateway](agents.md#codex-cli) to the example above, keep your existing `[agents]` table and merge in these settings. Use one table per name. In the profile, `codex` is the client name even when you sign in with ChatGPT.

```toml
[arbiter]
method = "webauthn"

[agents]
write = true
rules = ["project"]
keep_out = ["migrations/", "LICENSE"]

[agents.hooks.codex]
write = true
```

**Already installed the Git hooks from step 3?** Use the same Python installation with the `arbiter` extra. Look for three Git hook upgrades in `repofiles diff`. With your approval, repofiles backs up the unmodified standard hooks and replaces them with hooks that require Arbiter. Your commits and pushes will also need approval. [Check the upgrade rules](arbiter.md#upgrade-standard-git-hooks).

When Codex sends a patch through this gateway, repofiles refuses changes to `migrations/` or `LICENSE` without prompting. An eligible patch to the README goes to you for review. You can decline or approve that exact request with your passkey. A second attempt needs a new decision. The client still applies its own permissions.

The gateway also refuses shell calls. With it enabled, run the test command from your own trusted terminal or a separate test workflow.

| Client | Profile table | Where to check |
|---|---|---|
| Codex | `[agents.hooks.codex]` | Check `.codex/hooks.json` and the script in `.codex/hooks/`. Review the actual command in `/hooks` after trusting the project. |
| Claude Code | `[agents.hooks.claude]` | Open the Git root. Review `.claude/settings.json` and the script in `.claude/hooks/`. A child session may miss the hook. |
| Gemini CLI | `[agents.hooks.gemini]` | Start at the root. Review `.gemini/settings.json` and the script in `.gemini/hooks/`. |
| GitHub Copilot | `[agents.hooks.copilot]` | Review both files in `.github/hooks/`. A separate cloud workspace cannot use your laptop’s local listener by default. |

Run `repofiles diff` and inspect the plan. For each operation that needs approval, start `repofiles arbiter listen` in a separate trusted terminal. Run `repofiles apply`, review the files, stage only what you intend to keep, then run `repofiles check` and `repofiles doctor --repo .`. Confirm a refusal and a fresh approval in the client itself before using it on real work.

If you omit `write` or set it to `false`, repofiles leaves any existing gateway in place and reports it. The hook may still run. The check fails until you resolve the leftover files. See the [three CLI formats](agents.md) and [Copilot setup](copilot.md) for migration, trust and failure behavior.

`repofiles lock` protects the selected settings directory against accidental changes. The owner can undo a normal lock. `lock --hard` needs administrative privileges, which some machines grant without a password. Git metadata is excluded. A lock does not prevent another process with sufficient privileges from changing permissions. `repofiles doctor` reads the directory status without writing a probe file.

## GitHub settings

First compare your profile with the live settings. This step makes no changes.

```bash
repofiles github
```

After reviewing the complete plan, you can request the changes.

```bash
repofiles github --apply
```

It covers merge settings, branch and tag rules, security, Actions, labels and topics. The [GitHub CLI](https://cli.github.com) handles authentication. It cannot make a repo public, rename it, archive it or delete the repository. Updating a named ruleset can replace existing protections. Compare the entire rule before applying it.

A comparison returns 0 when the requested settings match, 1 when a complete plan has changes, and 2 when a required read fails or is incomplete. A failed read stops the whole plan, including `--apply --yes`. Repofiles checks the plan again before writing. Each GitHub CLI request has a 30-second limit.

A sequence of GitHub writes can stop halfway through. A lost response can mean GitHub made the change. Repofiles stops at the first refusal or uncertain response, reports which requests were skipped and does not retry the write. Check the actual repository and run `repofiles github` again with the same target before considering another apply. Keep your previous settings for recovery.

Rule availability depends on the repository's visibility and plan. The Git hooks still guard local operations when installed and active.

## On a build server

You can run your checks locally with GitHub Actions unavailable or turned off. You can also run the same packed rules check on another CI service. GitHub Actions is one way to get that second pass on a pull request. Decide separately whether a passing check is required to merge.

A commit made on GitHub never touches the hooks on your laptop. To check a pull request, give the runner a reviewed copy of your rules.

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
      - run: python -I -m pip install --no-deps "repofiles==0.5.0"
      - run: python -I -m repofiles check --pack .github/repofiles.json
```

This example uses the published 0.5.0 package. It needs no agent, passkey or listener. The pack lets CI check the files and rules. A forbidden tracked file can fail the check even if someone used the web editor.

If you use the [composite action](https://github.com/aabiro/repofiles/blob/v0.5.0/action.yml), pin the full reviewed commit for the release you use. Its default `run: "false"` skips custom commands. Only use `run: "true"` with trusted inputs. Profiles with Arbiter refuse to run commands from a pack. Run your project tests separately in the workflow. Keep pull request jobs isolated from secrets and release permissions. Review changes to the workflow, action and pack themselves.

### Which rules reach an agent?

| Where | What happens |
| --- | --- |
| In your clone | A coding agent that runs Git normally triggers the hooks you installed there. |
| In a cloud workspace | Commit `AGENTS.md` so agents that read it see your instructions. `agents.keep_out` asks them to check with you before editing a file. On its own it cannot block a write. Whether an agent honors a gateway depends on its runtime. The local Arbiter listener is unavailable in a separate cloud workspace. |
| On a pull request | The runner uses the committed pack. It skips local Git configuration and the generated `AGENTS.md` block comparison. A detached checkout also skips branch name checks. |

`github.actions.enabled` switches Actions for the whole repository. GitHub manages [Copilot cloud agent access](https://docs.github.com/en/copilot/how-tos/manage-your-account/manage-policies) separately. [Copilot hooks](https://docs.github.com/en/copilot/reference/hooks-reference) in `.github/hooks/` can deny tool calls during a session, and `repofiles apply` writes them when your profile [switches them on](copilot.md). The Git hooks installed by `repofiles apply` live in `.git/hooks/` and stay in that clone.

## Share profiles

```bash
repofiles get https://github.com/someone/repofiles
repofiles use someone/web
```

A borrowed profile can't run anything until you say `repofiles trust someone/web`. If it changes, you're asked again.

## Fingerprints

Each set of rules has a fingerprint. `repofiles check --record result.json` writes which rules a commit was checked against, and what came out. No names, emails or code. `repofiles sign` signs it with your SSH key, and `repofiles verify` checks it.

Choose a new path for each record. A record reports a result and cannot prove the checks actually ran. Verification rejects inconsistent results. To authenticate a record, supply both `--who` and `--signers`. Verification without them checks no signature. A signature identifies the signing key. It cannot establish who wrote the code or who approved release.

## Security and human approval

**No agent should get an action through a repofiles gateway without a human approving that exact request.** This applies to every supported client. A model’s verdict, a typed “yes” or an MCP response cannot grant approval.

| Where | What you can control |
|---|---|
| Your settings | Keep your profiles private. Inspect borrowed profiles before trusting them. Changes to a borrowed profile require fresh trust. On Linux and macOS, lock your settings against accidental edits. |
| Your files | Preview changes with `repofiles diff`. Check destinations, links and permissions. Keep backups of managed files before replacing them. Turning off a gateway leaves its files for you to inspect and remove. |
| Commits and pushes | Use Git hooks to check staged files for common secrets, forbidden files and conflict markers. Check commit messages and author email, run tests and block unwanted pushes to protected branches. |
| Pull requests and releases | Check workflow permissions, pinned actions, timeouts, dependency updates and release tags. Configure GitHub rules for reviews, required checks, signed commits, protected branches and tags, secret scanning and push protection. |
| Agent tools | Share instructions through `AGENTS.md`. Enable a gateway per client. Choose which paths to protect and which tools to deny. The gateway refuses protected targets, shell calls and unsupported requests before asking you. |
| Your decision | On Linux and macOS, review the repository, branch and proposed operation. Verify with an enrolled passkey or compatible security key. A refusal, missing listener, changed request, reused response or two-minute timeout grants no approval. |
| GitHub changes | An incomplete comparison stops the plan. A failed or uncertain write stops the batch. Check GitHub again before retrying because earlier changes may already be live. |
| Your records | Record the commit, file tree, rules fingerprint and check results. Sign the record with SSH and verify it against trusted signers. A signature identifies the key used. |

**Upgrading from an older version?** Earlier gateways could allow calls without your approval. Installing a new package does not replace scripts already in your repos. Keep agents out until you’ve checked each installation, enabled Arbiter and tested a refusal. [Follow the upgrade steps](arbiter.md#upgrade-an-existing-gateway).

**Check the whole path.** An agent can read Markdown instructions. Connecting an MCP server does not make every tool read them or pass through the hook. Test a refusal in each client before giving it access to real work. If the client skips the hook, continues after a client-side timeout, or can write directly, repofiles cannot enforce that decision. Keep sensitive files, credentials and publication rights under separate control.

## What it can't do

- Local Git hooks only cover Git operations that invoke them in that clone. Another clone, a web edit or an API call through an MCP server can miss them. To protect a remote branch, configure rules on your Git host.
- The search for passwords and keys finds common shapes only. For a full scan, use a tool made for it.
- GitHub settings are for GitHub. The rest works with any Git host.
- The base test workflow targets Linux, macOS and Windows. Windows needs Git for Windows. The POSIX lock and local Arbiter listener are unavailable there.

## Troubleshooting

| What you see | What to do next |
|---|---|
| `check` reports differences on the first run | Read each finding. A starter may require files you have to supply. Inspect `repofiles diff` before making changes. |
| `apply` printed manual steps | Inspect the worktree and existing hooks. Resolve the steps and check again. A guarded plan with a manual step stops before writing. An ordinary plan may already have made changes. |
| A hook file exists but nothing happens | Check `git config --show-origin --get core.hooksPath`, run `repofiles doctor --repo .` from the Git root and review the actual client’s trust and discovery. Try a refusal in a disposable repo. |
| The installed version and the client disagree | Compare `repofiles --version` and the Python import check in [Install](#install) in the exact environment the client uses. |
| A gateway request times out | No approval was granted by Arbiter. Check whether the client still acted, then investigate its timeout policy before trying again. |
| A GitHub write loses its connection | Check the destination and compare again. An earlier request may have succeeded. Never retry an uncertain write blindly. |
| A signed check record needs validation | Check the signature against a signer list you trust independently. Compare the recorded commit, tree, rule fingerprint and results with what you intended to test. |

## A note from [@aabiro](https://github.com/aabiro) for 0.5.0

**I started repofiles because my coding agents weren’t listening.**

“Run the tests. Ask before adding a dependency. Tell me what failed.” I kept typing the same things at the start of every session. I wanted to write them down once and have them there the next time I opened a project.

I already had dotfiles for my machines. Why couldn’t I do that for my repos? That’s how repofiles started.

What surprised me was how naturally security and testing came together in one profile. You can keep `.env` out of a commit, run your tests before a push and bring those checks into a pull request. You can take that setup with you to your next repo, too.

**It’s like having a second set of eyes on your tests.** An agent can run tests as it works. GitHub Copilot’s cloud agent can do that in a temporary workspace on [GitHub Actions](https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/customize-the-agent-environment). When you open a pull request, a separate workflow can run your tests again and check the change against your repo’s rules.

On this project, the pull request checks caught a [file handling bug on Windows](https://github.com/aabiro/repofiles/actions/runs/52329466958) after the same tests passed on Linux and macOS. After the fix, [all six jobs passed](https://github.com/aabiro/repofiles/actions/runs/52331378403). You can also run the checks yourself. Repofiles works locally without an agent or a GitHub Actions runner.

The gateway is where it clicked for me. Say you want an agent to leave your database migrations alone. Put `migrations/` on one list. Repofiles can put it under **Ask before changing** in `AGENTS.md` and use that same list to block a direct edit when the agent’s client runs the hook and honors the result.

**[Arbiter](arbiter.md) is the next step.** My rule is simple. An agent can ask. You decide. Every gateway you enable in 0.5.0 requires fresh passkey approval for each eligible action. Saying yes once never gives the agent a standing yes.

I hope repofiles earns a place in your toolkit. [Tell me what you’re building and what would help you next](https://github.com/aabiro/repofiles/issues/new?template=idea.yml). Found a bug? [Follow the steps in the bug report](https://github.com/aabiro/repofiles/issues/new?template=bug.yml). Please [report security issues privately](https://github.com/aabiro/repofiles/security/advisories/new).

This is just the start. **Keep building.**

![A check finds a leaked key and missing setup, apply fixes the setup, and the next commit with a key in it is stopped](demo.gif)

## License

MIT
