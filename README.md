# repofiles

![repofiles: dotfiles, but for your repos](https://raw.githubusercontent.com/aabiro/repofiles/main/.github/assets/og.png)

**Dotfiles set up your computer. Repofiles set up your repos, and tell your AI agents the rules.**

Write down once how you like a repo to be: Git settings, commit messages, branches, code checks, GitHub settings, and the rules AI agents follow. Keep it in `~/.repofiles`. Use it everywhere.

![A check finds a leaked key and missing setup, apply fixes the setup, and the next commit with a key in it is stopped](https://raw.githubusercontent.com/aabiro/repofiles/main/docs/demo.gif)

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

## Rules AI agents can't miss

`apply` keeps a block in `AGENTS.md`, which most coding agents read, and points `CLAUDE.md` to it. The Git rules, commands and limits in that block come from the same settings the hooks check. Change one setting, and the rule and the check change together. What you wrote in those files stays.

`repofiles lock` closes `~/.repofiles`, so an agent can't change your rules by accident. `lock --hard` needs your password to undo.

## GitHub settings

```bash
repofiles github                 # compare. Changes nothing
repofiles github --apply         # asks first
```

It covers merge settings, branch and tag rules, security, Actions, labels and topics. It uses the [GitHub CLI](https://cli.github.com), so it never sees your token. It can't make a repo public, rename it, archive it or delete anything.

On GitHub's free plan, branch rules only work in public repos. The Git hooks still guard your own pushes.

## On a build server

```bash
repofiles pack                   # writes .github/repofiles.json. Commit it
```

```yaml
- uses: aabiro/repofiles@<full commit>
```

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
