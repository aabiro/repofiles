# repofiles

[![GitHub release](https://img.shields.io/github/v/release/aabiro/repofiles?label=GitHub)](https://github.com/aabiro/repofiles/releases/latest)
[![PyPI version](https://img.shields.io/pypi/v/repofiles)](https://pypi.org/project/repofiles/)
[![Tests on main](https://img.shields.io/github/actions/workflow/status/aabiro/repofiles/ci.yml?branch=main&label=tests%20on%20main)](https://github.com/aabiro/repofiles/actions/workflows/ci.yml)
[![MIT license](https://img.shields.io/github/license/aabiro/repofiles)](https://github.com/aabiro/repofiles/blob/main/LICENSE)

**Dotfiles for your Git repos.** Write a rule once, preview what it would change and use it in as many projects as you like. One profile can keep `.env` out of commits, run tests before a push and give coding agents the same instructions in every repo.

[Documentation](https://github.com/aabiro/repofiles/tree/main/docs) · [Settings](https://github.com/aabiro/repofiles/blob/v0.5.0/docs/settings.md) · [Agent setup](https://github.com/aabiro/repofiles/blob/v0.5.0/docs/agents.md) · [Arbiter](https://github.com/aabiro/repofiles/blob/v0.5.0/docs/arbiter.md)

## Install

Choose one. The base CLI needs Git and Python 3.11 or later. It works locally without an agent, a GitHub account or a CI service.

| Install with | Command |
|---|---|
| uv | `uv tool install repofiles` |
| pipx | `pipx install repofiles` |
| pip in an active virtual environment | `python -m pip install repofiles` |

This guide covers repofiles 0.5.0. Check `repofiles --version`. To pin this release, use `uv tool install repofiles==0.5.0`. **Already using a gateway?** Pause your client and [follow the upgrade steps](https://github.com/aabiro/repofiles/blob/v0.5.0/docs/arbiter.md#upgrade-an-existing-gateway). Older scripts can stay active after a package upgrade.

## Set up your first repo

A project can have several Git repos. A **profile** holds settings you can reuse across them. Try `repofiles check --profile solo` in a trusted repo for a read-only comparison. To start with just your own rules, create a blank profile once. If another tool owns `~/.repofiles`, set `REPOFILES_HOME` to a separate directory first and use it consistently.

```bash
repofiles init
```

Add these tables to the new `~/.repofiles/profiles/mine/profile.toml` or the path printed by `init`.

```toml
[git]
hooks = true

[files]
forbidden = [".env"]
```

In your repo’s root, select the profile and preview the plan.

```bash
repofiles use mine
repofiles diff
```

If the plan looks right, apply it and check the result.

```bash
repofiles apply
repofiles doctor --repo .
repofiles check
```

An active pre-commit hook now blocks a staged `.env` addition or update. Repofiles leaves existing hooks and custom hook paths for you to integrate. Review any manual steps and the Git diff. A multi-file apply can stop partway through. Repeat the selection, preview and setup in each clone.

## Give your agents the same instructions

In `~/.repofiles/profiles/mine/agents/project.md`, write what you want your agents to do.

```markdown
## How we work

- Run `python -m pytest -q` before proposing a change.
- Ask me before adding a dependency.
- Tell me which tests passed, which failed and which you couldn’t run.
```

Edit the existing `[agents]` table in your profile. Keep your other settings.

```toml
[agents]
write = true
rules = ["project"]
keep_out = ["migrations/"]
```

Preview and apply again. Check the managed section in `AGENTS.md`. Codex reads it directly. To link your own guide, add `read_first = ["MCP.md"]` under `[agents]`. You supply that file. Instructions guide an agent. They cannot block writes.

## A note from [@aabiro](https://github.com/aabiro) on agent approval

I started repofiles because my agents weren’t listening. I kept typing the same three things every time I opened a project. Now I write them down once. For the decisions I want to make myself, I built Arbiter.

### The repofiles gateway

Gateways are off by default. Each enabled gateway requires **Arbiter** and fresh passkey approval for every eligible request. Protected edits and shell calls are refused. Silence grants nothing. A client that skips or ignores the hook can still act. Keep sensitive access separate.

For a first trial on Linux or macOS, run `python -m pip install "repofiles[arbiter]==0.5.0"` in a dedicated virtual environment. [Enroll and test one file](https://github.com/aabiro/repofiles/blob/v0.5.0/docs/arbiter.md#try-one-file-without-any-agent) before enabling a client. To try only Codex, merge these settings into your profile, keeping each table once.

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

Review `repofiles diff`. Follow the [client checks](https://github.com/aabiro/repofiles/blob/v0.5.0/docs/agents.md#codex-cli) before relying on a gateway. Guarded Git operations may also require approval. [Copilot setup](https://github.com/aabiro/repofiles/blob/v0.5.0/docs/copilot.md) covers its separate hook format and cloud limits.

## Profiles

| Profile | For |
|---|---|
| `solo`, `team`, `open-source` | Choose a starting point for the way you work |
| `python`, `node`, `website` | Add project-specific checks |
| `strict` | Add stricter rules |
| `base`, `agents`, `ci`, `conventional` | Combine individual sets of rules |

For a second check on pull requests, inspect the output of `repofiles pack` before committing it and use the [optional GitHub Action](https://github.com/aabiro/repofiles/blob/v0.5.0/action.yml). Local hooks only cover the clone where they run.

I hope repofiles earns a place in your toolkit. This is just the start. **Keep building.**

[Report a bug](https://github.com/aabiro/repofiles/issues/new?template=bug.yml) · [Share an idea](https://github.com/aabiro/repofiles/issues/new?template=idea.yml) · [Report a security issue privately](https://github.com/aabiro/repofiles/security/advisories/new)

## License

[MIT](https://github.com/aabiro/repofiles/blob/v0.5.0/LICENSE)
