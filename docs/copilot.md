# Copilot agent hooks

This page describes the optional **standard** hook. The [Arbiter variant](arbiter.md) requires a local listener, trusted Python with the optional extra and the assigned profile. A remote cloud worker cannot reach your local listener. Verify the actual client and keep server-side protections in place.

The repofiles gateway is a hook that an agent program asks before each tool call.
This page is about the first one, for GitHub Copilot's agent. The hooks for
Claude Code, Codex and Gemini CLI have [a page of their own](agents.md).

Use a profile to stop specific Copilot tool calls or give feedback after an edit.
This is off by default. Local Git hooks still run at commit or push time.
GitHub Actions workflows and repository permissions stay as they are.

## Try it in a test repo

Use the same `agents.keep_out` list for agent instructions and Copilot hooks.
If you already have an `[agents]` table, keep it and add any missing paths.
`agents.keep_out` holds for every agent program. `agents.after_edit` is not
Copilot's own either, but so far only this hook reads it.
Only the table `[agents.hooks.copilot]` is Copilot's own. It switches the
hook on, and it can name Copilot tools to deny.

```toml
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

If you wrote a profile for version 0.2.0, its `[copilot]` table still works
and means the same: `generate_hooks` is `write`, `deny` is `deny_tools`, and
`after_edit` is `agents.after_edit`. Say each thing once, in one spelling.

If you tried the development version, move any `copilot.protected` entries
into `agents.keep_out`, remove the old key and regenerate any saved packs.

1. Run `repofiles diff` to preview the changes, then `repofiles apply`.
2. Review both `.github/hooks/repofiles.json` and `.github/hooks/repofiles.py`.
   The first registers the hooks and passes the policy as data. The second needs
   Bash and Python 3.11+ on the runner. It works without installing repofiles there.
3. Stage both files and run `repofiles check`. It checks that Git tracks both
   files and their contents match the profile. Packed profiles work too.
4. For Copilot cloud agent, merge the reviewed files into the default branch.
   Start a new task and check the session logs for the expected tool decisions.
   Check that an ordinary change succeeds and an attempted edit to a harmless
   protected fixture returns the profile's denial. An unchanged file alone
   does not prove a hook ran. The same files work in compatible Copilot CLI sessions.
5. For Copilot's command line program, trust the folder. It runs a repo's hooks
   only in a folder you have trusted. In any other folder it skips them and
   says so in a warning, and nothing is refused.

Version 1.0.126 of the command line program was tried in a scratch repo with
made-up files. In a trusted folder it refused an edit to a protected path with
the profile's denial and let an ordinary edit through. In a folder that was not
trusted, the same edit went through. Copilot cloud agent was not tried.

## What the controls cover

- `deny_tools` blocks exact, case-sensitive tool names in `preToolUse`. To block
  every call to the Bash tool, add `"bash"`. That may also prevent running tests.
- `agents.keep_out` covers direct edits made with `edit`, `create`, `write`,
  `str_replace_editor`, `write_file` and `replace_string_in_file`. A bare name
  or glob matches anywhere. A directory ending in `/` includes its contents.
  Directory globs such as `build*/` match whole path components. Matching
  ignores case on every platform, so `LICENSE` also covers `license`.
  The editor's read-only `view` command skips edit checks unless the tool
  itself is denied. The hook checks the requested path and symlink destination.
  It refuses edits if it cannot identify one path inside the repo.
- For `apply_patch`, the hook checks every add, update, delete and move path
  before the tool runs. A single protected target blocks the entire patch.
  It accepts a `*** Begin Patch` block as text or in a single `input`, `patch`,
  `patchText` or `patch_text` field, including JSON-encoded arguments.
  With path protection enabled, unknown formats, patches over 1,048,576
  characters and patches with more than 64 path headers are denied.
  To block all patches, include `"apply_patch"` in `deny_tools`.
- `agents.after_edit` uses `postToolUse` to report a Python syntax error in a UTF-8
  `.py` file or the first line with trailing spaces or tabs. It skips binary
  files and files over 1 MiB. For a patch it reports the first affected file
  with feedback, counting headers from 1, including move destinations.
  It never runs edited code or undoes an edit.

These checks depend on Copilot delivering the tool events. A shell command
or an unrecognized tool can change a protected file outside the checks.
Deny those tools by name if needed. A timed-out hook can also miss a call. Keep branch protections, review and CI in place.
See the [GitHub hook reference](https://docs.github.com/en/copilot/reference/hooks-reference)
for event formats and runtime limits.

## Update or turn off

After changing the profile, run `repofiles diff` and `repofiles apply` again.
If a file differs from the expected output and this clone has no record of
writing its current contents, repofiles stops even with `--force`. Back up and
review that file before moving it aside and regenerating the pair.

To turn the hooks off, set `write = false` and remove the two generated
files in a reviewed change. Repofiles never deletes them. With that explicit
setting, `repofiles check` fails while either of the two files is still in the
repo, and passes once both are gone. Leaving the table or `write` out leaves
the files in place. The hook may still run. `apply` reports the files and
`check` fails until you make a choice or remove the files yourself.
