# Architecture

repofiles reads settings from profiles in `~/.repofiles` and checks or sets up a Git repo with them. The base CLI uses the Python standard library and Git. The optional Arbiter extra uses Yubico's WebAuthn library for local approval.

## Where things are

| File in `src/repofiles` | What it does |
|---|---|
| `schema.py` | The standard: every setting, its kind and its meaning. Start here |
| `profile.py` | Finds profiles, puts them together, takes the fingerprint |
| `check.py` | One small function for each rule. Changes nothing |
| `apply.py` | Plans and applies changes to a repository, including backups |
| `safeio.py` | Validates ordinary file targets and prepares replacement bytes before switching files |
| `gateway.py` | For Claude Code, Codex and Gemini CLI: the hook's script, and its one entry in a JSON file the owner may already have |
| `gateway_hook.py`, `copilot_hook.py` | Shared path matching, input parsing and Copilot feedback. These modules cannot grant approval |
| `approval_hook.py`, `agent_request.py` | The only generated agent gateway. Checks the selected profile, script, registration and targets, then requests one-use approval |
| `arbiter.py` | Prepares one request, verifies the assertion and checks the action again |
| `approver.py`, `approval.html` | One local listener and a browser page for the owner |
| `passkey.py` | Enrollment and WebAuthn verification through the optional dependency |
| `hooks.py` | What runs on commit and push |
| `github.py` | Compares and changes settings on GitHub, through `gh` |
| `record.py` | Fingerprint records, signing and checking |
| `lock.py` | Closes and opens `~/.repofiles` |
| `cli.py` | The commands |
| `starters/` | The profiles that come with it |

## How a check travels

`cli.py` finds which profiles the repo uses, `profile.py` turns them into one set of settings, and `check.py` runs each rule whose setting is there.

## What must never happen

- Inspection alone changes a repository. Keep explicit effects like `check --run` and `check --record` separate.
- A guarded operation proceeds on silence, a typed answer or an invalid assertion.
- `apply` deletes a file, or writes over one a person changed.
- A borrowed profile runs a command before the owner trusts it.
- A found password or key is printed.
- A profile makes a repo public, renames it or archives it.
