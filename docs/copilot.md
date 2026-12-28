# Copilot agent hooks

A Copilot gateway is optional. Once enabled, it uses [Arbiter](arbiter.md) for every eligible request, just like the [other three clients](agents.md). The pre-tool hook is required even if you only selected feedback after edits. A tool request cannot authorize itself.

**Local approval and cloud work are separate.** A local Copilot CLI session can use a trusted Python installation and local listener. An ordinary remote session has no access to the listener on your laptop. Keep credentials and privileged operations out of that session. Never expose the approval socket or share a browser link to make cloud automation proceed.

A [Copilot cloud agent workspace](https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/customize-the-agent-environment) can run automated checks on GitHub Actions. A pull request workflow can independently check a rules pack and run tests. Neither step grants permission for an agent action. Repofiles also works without either service.

## Try it in a test repo

Use the same `agents.keep_out` list for agent instructions and Copilot hooks.
If you already have an `[agents]` table, keep it and add any missing paths.
`agents.keep_out` holds for every agent program. `agents.after_edit` is not
Copilot's own either, but so far only this hook reads it.
Only the table `[agents.hooks.copilot]` is Copilot's own. It switches the
hook on, and it can name Copilot tools to deny.

```toml
[arbiter]
method = "webauthn"

[agents]
keep_out = [".github/workflows/", ".github/hooks/", "LICENSE", "*.lock"]
after_edit = ["python-syntax", "trailing-whitespace"]

[agents.hooks.copilot]
write = true
deny_tools = ["bash"]
```

With `agents.write` enabled, the agent instructions ask before changes to these
paths. With Copilot hooks enabled, matching edits are denied. The hook works
even if `agents.write` is off. Inherited paths count too.

Older `[copilot]` keys are still read. You must also enable Arbiter for a gateway.
`generate_hooks` is `write`, `deny` is `deny_tools`, and
`after_edit` is `agents.after_edit`. Say each thing once, in one spelling.

If you tried the development version, move any `copilot.protected` entries
into `agents.keep_out`, remove the old key and regenerate any saved packs.

1. [Enroll a passkey on a trusted local machine](arbiter.md#try-one-file-without-any-agent). Use Python 3.11 or later with the Arbiter extra. Verify that `python3 -I -c 'import repofiles, fido2'` succeeds in the client environment.
2. Assign your profile and inspect `repofiles diff`. Start `repofiles arbiter listen` in a separate trusted terminal. Review and approve the exact `repofiles apply` plan.
3. Inspect `.github/hooks/repofiles.json` and `.github/hooks/repofiles.py`. The first registers a command hook. The second pins your profile fingerprint. The hook reads the assigned, trusted profile locally. It needs Git and a POSIX shell.
4. Stage the reviewed files and run `repofiles check` and `repofiles doctor --repo .`. A pack lets another machine check the files without authority to approve requests.
5. Inspect the settings before trusting the project in Copilot. In a disposable repo, [exercise the refusals and a verified Yes](arbiter.md#test-every-client-you-enable). A client can skip hooks in an untrusted folder. Verify the actual files and logs.

An earlier Linux trial used Copilot CLI 1.0.126 and an older filter. It refused a protected edit in a trusted folder and missed it in an untrusted one. That trial did not test these passkey hooks or the cloud agent.

## What the controls cover

- `deny_tools` blocks exact, case-sensitive tool names in `preToolUse`. Shell calls and unknown tools are already refused. Run tests separately.
- `agents.keep_out` covers direct edits made with `edit`, `create`, `write`,
  `str_replace_editor`, `write_file` and `replace_string_in_file`. A bare name
  or glob matches anywhere. A directory ending in `/` includes its contents.
  Directory globs such as `build*/` match whole path components. Matching
  ignores case on every platform, so `LICENSE` also covers `license`.
  Supported reads, including `view`, require approval too. Protected paths, links, ambiguous targets and paths outside the repository are refused.
- For `apply_patch`, the hook checks every add, update, delete and move path
  before the tool runs. A single protected target blocks the entire patch.
  It accepts a `*** Begin Patch` block as text or in a single `input`, `patch`,
  `patchText` or `patch_text` field, including JSON-encoded arguments.
  Unknown formats and patches with more than 64 path headers are denied. The entire incoming event must fit within 512 KiB.
  To block all patches, include `"apply_patch"` in `deny_tools`.
- `agents.after_edit` uses `postToolUse` to report a Python syntax error in a UTF-8
  `.py` file or the first line with trailing spaces or tabs. It skips binary
  files and files over 1 MiB. For a patch it reports the first affected file
  with feedback, counting headers from 1, including move destinations.
  It never runs edited code or undoes an edit.

**Test delays in your actual client.** A command hook can explicitly deny a tool call. [GitHub documents](https://docs.github.com/en/copilot/reference/hooks-reference) that a client-side command hook timeout can fall back to the normal permission flow. Repofiles gives the owner 120 seconds. Its POSIX watchdog aims to refuse after 135 seconds if the script stalls, before the requested 150-second client timeout. A missing, stalled or ignored hook cannot guarantee a refusal in the client. If a test gets through, keep that client away from sensitive work.

## Update or turn off

Pause the client first and [review the upgrade steps](arbiter.md#upgrade-an-existing-gateway). Inspect `repofiles diff` and approve a new `repofiles apply` plan.
If a file differs from the expected output and this clone has no record of
writing its current contents, repofiles stops even with `--force`. Back up and
review that file before moving it aside and regenerating the pair.

To turn the hooks off, set `write = false` and remove the two generated
files in a reviewed change. Repofiles never deletes them. With that explicit
setting, `repofiles check` fails while either of the two files is still in the
repo, and passes once both are gone. Leaving the table or `write` out leaves
the files in place. The hook may still run. `apply` reports the files and
`check` fails until you make a choice or remove the files yourself.
