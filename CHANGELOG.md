# Changelog

## 0.3.0

- The hook that an agent program asks before each tool call has a name now: the repofiles gateway.
- Its settings no longer depend on one agent program. What holds for every program stays in `[agents]`: `agents.keep_out`, and the new `agents.after_edit`. What belongs to one program has a table of its own: `[agents.hooks.copilot]`, with `write` and `deny_tools`. A later program adds a table and changes nothing else.
- The `[copilot]` table of 0.2.0 still works and means the same: `generate_hooks` is `write`, `deny` is `deny_tools`, and `after_edit` is `agents.after_edit`. A profile that says one setting in both spellings is refused. To start a list afresh, `replace` names `agents.hooks` or `agents.after_edit`.
- The hook itself has not changed. The same settings give the same two files, byte for byte, also from a pack that 0.2.0 saved.
- `repofiles check` reports the hooks as `agents.hooks.copilot`. It was `copilot.generate_hooks`.
- The README shows how to switch a hook on, and says when `agents.keep_out` refuses and when it only asks.

## 0.2.0

- A profile can now write hooks for GitHub Copilot's agent. Set `copilot.generate_hooks = true`, and `repofiles apply` writes `.github/hooks/repofiles.json` and `.github/hooks/repofiles.py`. Copilot asks the hook before each tool call. It is off until you switch it on.
- The hook refuses an edit to any file in `agents.keep_out`, whether it comes as a direct edit or inside a patch. `agents.keep_out` is now one list for two things: the "Ask before changing" part of `AGENTS.md`, and this refusal.
- `copilot.deny` names tools that Copilot may not use at all. `copilot.after_edit` reports Python syntax errors and trailing whitespace after an edit.
- `repofiles check` says when the hooks it wrote are missing or no longer match the profile.
- The README shows how to check a pull request with GitHub Actions, and which rules reach an agent in which place. `docs/copilot.md` explains the hooks and what they do not cover.

## 0.1.3

- The README draws `~/.repofiles` as a tree.
- A new part of the README explains the three Git hooks: when each one runs, what it checks, and when it steps aside.
- The README says exactly which changes the hooks never see.
- The picture at the top shows the pip command too.
- No change to the code.

## 0.1.2

- Windows joins Linux and macOS: the tests run on all three.
- On Windows, your own check commands run in the `sh` that comes with Git for Windows, as Git's hooks do.
- A half-done merge is seen in a file with Windows line endings.
- A version tag publishes the release by itself, to PyPI and to GitHub.

## 0.1.1

- It is on PyPI now: `uv tool install repofiles`.
- The picture in the README shows on PyPI too.
- `repofiles` is one of the package's keywords.
- A branch rule that blocks updates is covered by a test. The code already handled it.

## 0.1.0

First release.
