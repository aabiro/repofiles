# Architecture

repofiles reads settings from profiles in `~/.repofiles` and checks or sets up a Git repo with them. It is plain Python with no packages, so it installs anywhere.

## Where things are

| File in `src/repofiles` | What it does |
|---|---|
| `schema.py` | The standard: every setting, its kind and its meaning. Start here |
| `profile.py` | Finds profiles, puts them together, takes the fingerprint |
| `check.py` | One small function for each rule. Changes nothing |
| `apply.py` | Sets a repo up. The only file that writes into a repo |
| `gateway.py` | For Claude Code, Codex and Gemini CLI: the hook's script, and its one entry in a JSON file the owner may already have |
| `gateway_hook.py`, `copilot_hook.py` | The hook scripts that are copied into a repo. They run there without repofiles |
| `hooks.py` | What runs on commit and push |
| `github.py` | Compares and changes settings on GitHub, through `gh` |
| `record.py` | Fingerprint records, signing and checking |
| `lock.py` | Closes and opens `~/.repofiles` |
| `cli.py` | The commands |
| `starters/` | The profiles that come with it |

## How a check travels

`cli.py` finds which profiles the repo uses, `profile.py` turns them into one set of settings, and `check.py` runs each rule whose setting is there.

## What must never happen

- `check`, `diff` and `github` without `--apply` change something.
- `apply` deletes a file of the owner's, or writes over one a person changed. The only things it takes away are its own: a gateway's script and entry, when a profile switches that hook off.
- A borrowed profile runs a command before the owner trusts it.
- A found password or key is printed.
- A profile makes a repo public, renames it or archives it.
