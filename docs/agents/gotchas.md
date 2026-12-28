# Gotchas

- On Windows a path starting with a single slash can change the root while keeping the drive. Check both the anchor and the resolved parent before writing. Close temporary files before cleanup even if a write fails. Tests must isolate both `HOME` and `USERPROFILE`.

- GitHub can omit `bypass_actors` for a reader without write access. A hidden list is unknown. Stop the whole plan when verification is incomplete. A failed read can be retried with a new comparison. A timed-out write may already have taken effect.

- The standard gateway and the [guarded gateway](../arbiter.md) handle unsupported calls differently. The latter requires the package and its optional extra under `python3 -I`. Testing the command directly cannot prove that a client found it or honored its decision.
- A verified browser response can be followed by a refused operation when the plan changes. Check the final exit status and resulting files.
- `agents.claude` requests the instruction pointer. `agents.hooks.claude.write` requests a gateway. They are independent. A previously generated pointer stays in place.

- A successful `apply` can still require manual review. Read its messages, inspect the Git diff and run `check`. A hook left in a repo can outlive the profile setting that installed it.
- To locate a missing Claude Code gateway, distinguish the folder where the client started from the Git root that the script can find once called.
- `doctor` must never create a test file in the settings directory. A name like `.probe` can already belong to the owner.
- A signature authenticates bytes. The record's summary must also agree with its check results.

- Tests that need a fake key build it from two pieces, or the hook stops the commit.
- After changing `schema.py`, run `python docs/make_settings.py`. A test fails if you forget.
- After changing a starter, run `repofiles apply` and `repofiles pack` here, because this repo uses them.
- GitHub doesn't send everything back as it was sent. A ruleset's `update` rule comes back without its parameters, for branches and tags alike. When the pretend GitHub in the tests and the real one disagree, change the pretend one first.
- `gateway_hook.py` is copied into other repos and must run on Python 3.9, in plain ASCII. Ruff holds that one file to 3.9 (see `pyproject.toml`). Its `same` and `matches` are copies of the ones in `copilot_hook.py`, and a test compares them.
- A hook script that is gone does not let calls through. Python ends with code 2 when it can't open a file, and code 2 is how a hook refuses in Claude Code, Codex and Gemini CLI.
- Other programs run the hooks in `.claude/settings.json` too. Copilot's command line program even calls its own tools by Claude Code's names there, with its own fields. So the standard gateway's script lets a call through when it can't read a path, instead of refusing it. And Claude Code's entry asks Git for the top of the repo when `CLAUDE_PROJECT_DIR` is missing, because not every one of those programs is known to set it.
- The gateway's entry goes into an owner's JSON file by putting text in place, not by writing the file again. `_in_place` in `gateway.py` gives up when it is not sure, and what it gives back is read again and compared with what the file should hold.
- Gemini CLI puts the project folder into the command as text, already quoted. So `$GEMINI_PROJECT_DIR` stands without quotes in the entry, as in Google's examples.
