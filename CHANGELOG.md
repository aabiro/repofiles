# Changelog

The versions follow [Semantic Versioning](https://semver.org). While the version starts with 0, a release may still change a setting or a command, and this page says so when one does.

## 0.5.0

- **Upgrade notice for gateway users.** All four client gateways require `[arbiter]` with `method = "webauthn"` and verified approval for each eligible action. Pause the client before upgrading. Existing scripts can still run under earlier rules until you [migrate each installation](https://github.com/aabiro/repofiles/blob/v0.5.0/docs/arbiter.md#upgrade-an-existing-gateway). No gateway, agent or CI service is required for the base CLI.
- `check` and `doctor --repo .` report enabled gateways without Arbiter. Older profiles and packs remain readable. `files.copy` cannot install a gateway in place of the managed script or registration. A guarded plan with a manual step stops before writing.
- Enabling Arbiter can upgrade the three standard Git hooks after approval. Only unmodified templates for the same Python installation qualify. Originals are backed up privately. Custom hooks, permission conflicts and a custom hooks directory require manual review.
- Hook commands find the Git root and refuse a missing interpreter. Claude Code and Codex entries request blocking on failure. Repofiles flags incompatible top-level keys in the Codex hooks file. Inspect client trust, timeouts and refusals separately.

- Write targets must stay relative to the repository. Profiles reject Windows drive and rooted paths on every platform. On Windows, reserved file names are refused too. A failed write closes its temporary file before cleanup so the original error remains visible.

- GitHub comparisons now stop on incomplete reads, including missing ruleset bypass lists and unavailable label pages. Changes are checked again before writing. After a failed or uncertain write, inspect GitHub and compare again before trying anything else. Earlier requests may already have succeeded.

- Repofiles runs on its own. `init` starts with an empty rule page and no client integrations. The commented setup example shows Codex first. Codex reads `AGENTS.md` directly. Choose `init --example` for a starter profile. The `agents`, `solo`, `team` and `open-source` starters keep shared instructions in `AGENTS.md`. To continue generating the Claude pointer, set `claude = true` under `[agents]`. Existing files stay in place. Refresh reviewed packs after updating a profile.
- [Arbiter](https://github.com/aabiro/repofiles/blob/v0.5.0/docs/arbiter.md) also offers single-use WebAuthn approval for selected local actions without any coding agent. It needs the `arbiter` extra, trusted enrollment and a local listener. The generated guarded gateways refuse unsupported calls. Confirm delivery and enforcement in each client. A program with the owner's permissions can still act outside the hooks.
- `apply` preserves existing gateway files when a switch is disabled or omitted. It warns about leftover components, and `check` fails until the owner resolves them. Review the plan and the resulting changes. Guarded apply stops on unresolved manual steps.
- In 0.4.0 the main Claude Code session directed a helper to implement automatic gateway removal. The helper implemented it and flagged the behavior. Release instructions were given while the maintainer's deletion question was still open. Version 0.4.1 stopped automatic removal. Upgrading cannot restore previously removed files. Check backups and version history if you used 0.4.0.
- Local writes check targets, modes and backups. `doctor --repo .` reports common setup problems without writing a probe. Record verification checks consistency and requires a signers file when verifying a named identity.

## 0.4.1

- Changed: `write = false` means the same for every agent program now. The hook must be gone, and you take it out. `apply` removes nothing and says what is still in the repo. `check` fails until it is gone, and passes once it is. In 0.4.0, `apply` removed the script and the entry for Claude Code, Codex and Gemini CLI by itself. In one case it also removed a settings file that was not its own: a file of yours that held nothing but the gateway's entry. `apply` deletes nothing again, as before 0.4.0.
- Changed: for Copilot, `check` with `write = false` now also fails while the script `.github/hooks/repofiles.py` is still in the repo, and not only the file that registers it. Once both are gone it passes, where it said nothing before.
- Changed: `apply` puts the gateway's entry into your settings file in place. Your indentation, your line ends and every other letter stay as they were, also in a file that is all on one line. In 0.4.0 the whole file was written again with two-space indentation.
- A settings file that names the gateway's script more than once, or beside a command of your own, is left alone, and `apply` and `check` say so. 0.4.0 rearranged such a file.
- The README's example for GitHub Actions names version 0.4.0. The one it named before, 0.3.0, cannot read a profile that switches on the gateway for Claude Code, Codex or Gemini CLI.

## 0.4.0

- The repofiles gateway can be written for three more agent programs: Claude Code, the Codex CLI and Gemini CLI. Each has a table of its own, `[agents.hooks.claude]`, `[agents.hooks.codex]` and `[agents.hooks.gemini]`, with `write` and `deny_tools`, as `copilot` has. Each is off until you switch it on.
- For each of them `repofiles apply` writes one script, `repofiles_gateway.py`, into `.claude/hooks/`, `.codex/hooks/` or `.gemini/hooks/`. It adds one entry to the program's own JSON file: `.claude/settings.json`, `.codex/hooks.json` or `.gemini/settings.json`. Everything else in that file stays where it is. A file that is not plain JSON is left alone, and `apply` and `check` print the entry to add by hand.
- The script refuses an edit to a path in `agents.keep_out`, and any tool in that program's `deny_tools`. It lets through what it does not know: another tool, a shell command, a path outside the repo.
- `write = false` takes the entry and the script out again, and nothing else. It is the first time `apply` removes anything, and it removes only what it wrote for itself.
- `repofiles check` reports each program as `agents.hooks.<program>`, and `repofiles diff` shows what `apply` would change.
- `agents.after_edit` is still read by the Copilot hook only.
- The Copilot hook has not changed. The same settings give the same two files, byte for byte.
- These three hooks follow the vendors' documentation of December 2026. Each was tried once against the program itself, on Linux: Claude Code 2.1.358, Codex CLI 0.179.0 and Gemini CLI 0.72.1. `docs/agents.md` says what each hook covers, what a developer has to do once, and what it does not cover.
- The Copilot hook was tried against GitHub Copilot's command line program for the first time, version 1.0.126. That program runs a repo's hooks only in a folder the developer has trusted, and `docs/copilot.md` says so now.
- Fixed: `apply` keeps the earlier contents of a file it changes in a folder named by the second. Two runs within one second shared that folder, and the later one wrote over the copy the earlier one had kept. Now such a run takes a folder of its own, and a kept copy is never written over.
- The name `arbiter` is reserved for future use. A profile can't set it yet.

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
