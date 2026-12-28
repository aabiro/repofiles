# Gotchas

- On Windows a path starting with a single slash can change the root while keeping the drive. Check both the anchor and the resolved parent before writing. Close temporary files before cleanup even if a write fails. Tests must isolate both `HOME` and `USERPROFILE`.

- GitHub can omit `bypass_actors` for a reader without write access. A hidden list is unknown. Stop the whole plan when verification is incomplete. A failed read can be retried with a new comparison. A timed-out write may already have taken effect.

- An old gateway may still run after a package upgrade. Every new one requires [Arbiter](../arbiter.md). Test with the trusted Python that the client runs under `python3 -I`. Never assume a file check proves the client actually used it.
- A verified browser response can be followed by a refused operation when the plan changes. Check the final exit status and resulting files.
- `agents.claude` requests the instruction pointer. `agents.hooks.claude.write` requests a gateway. They are independent. A previously generated pointer stays in place.

- Enabling Arbiter after the ordinary Git setup changes all three generated scripts. Upgrade only byte-identical standard hooks for this interpreter after approval, with private backups. Keep custom hooks for manual review.
- A guarded plan with any manual step stops before changing files. With an ordinary profile, `apply` can finish with manual steps outstanding. Inspect the Git diff and run `check`.
- To locate a missing Claude Code gateway, distinguish the folder where the client started from the Git root that the script can find once called.
- `doctor` must never create a test file in the settings directory. A name like `.probe` can already belong to the owner.
- A signature authenticates bytes. The record's summary must also agree with its check results.

- Tests that need a fake key build it from two pieces, or the hook stops the commit.
- After changing `schema.py`, run `python docs/make_settings.py`. A test fails if you forget.
- After changing a starter, run `repofiles apply` and `repofiles pack` here, because this repo uses them.
- GitHub doesn't send everything back as it was sent. A ruleset's `update` rule comes back without its parameters, for branches and tags alike. When the pretend GitHub in the tests and the real one disagree, change the pretend one first.
- Only `approval_hook.py` is copied into projects as an agent script. Keep it ASCII and pin the program and profile fingerprint. All clients share `gateway_hook.matches`. The Copilot post-edit command may report feedback after an edit. It grants no permission.
- Use Git to resolve the project root, quote paths and refuse a missing script or interpreter. Claude Code and Codex request `onFailure: "block"`. Check support and hook trust on the actual client version.
- Other clients can also read Claude settings. Unexpected tools or unreadable calls are refused. Test each client in isolation and in the actual combination of settings.
- The gateway's entry goes into an owner's JSON file by putting text in place, not by writing the file again. `_in_place` in `gateway.py` gives up when it is not sure, and what it gives back is read again and compared with what the file should hold.
- Codex CLI 0.179.0 ignored the entire hooks file when a top-level `model` or `$schema` key was present. A successful JSON parse was insufficient. Check discovery separately from hook trust.
