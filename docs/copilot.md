# Copilot agent hooks

Use a profile to stop specific Copilot tool calls or give feedback after an edit.
This is off by default. Local Git hooks still run at commit or push time.
GitHub Actions workflows and repository permissions stay as they are.

## Try it in a test repo

Add this table to a profile you use there. Pick only the rules you want.

```toml
[copilot]
generate_hooks = true
deny = ["bash"]
protected = [".github/workflows/", ".github/hooks/", "LICENSE", "*.lock"]
after_edit = ["python-syntax", "trailing-whitespace"]
```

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

## What the controls cover

- `deny` blocks exact, case-sensitive tool names in `preToolUse`. To block
  every call to the Bash tool, add `"bash"`. That may also prevent running tests.
- `protected` checks direct edits made with `edit`, `create`, `write`,
  `str_replace_editor`, `write_file` and `replace_string_in_file`. A bare name
  or glob matches anywhere. A directory ending in `/` includes its contents.
  The hook checks the requested path and symlink destination. It refuses a call
  to these tools if it cannot identify one path inside the repo.
- For `apply_patch`, the hook checks every add, update, delete and move path
  before the tool runs. A single protected target blocks the entire patch.
  It accepts a `*** Begin Patch` block as text or in a single `input`, `patch`,
  `patchText` or `patch_text` field, including JSON-encoded arguments.
  With path protection enabled, unknown formats, patches over 1,048,576
  characters and patches with more than 64 path headers are denied.
  To block all patches, include `"apply_patch"` in `deny`.
- `after_edit` uses `postToolUse` to report a Python syntax error in a UTF-8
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

To turn the hooks off, set `generate_hooks = false` and remove the two generated
files in a reviewed change. Repofiles never deletes them. With that explicit
setting, `repofiles check` flags a remaining registration file. Changing the
profile alone leaves existing hooks active until you remove their registration.
