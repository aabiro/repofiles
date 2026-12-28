# The repofiles gateway for Codex, Claude Code and Gemini CLI

A gateway is a command hook that a client can call before using a tool. All gateways start off. In 0.5.0 each one requires [Arbiter](arbiter.md), a trusted local installation and a fresh human decision for every eligible request. You can use the CLI without a gateway. [GitHub Copilot](copilot.md) uses the same decision rule with a different event format.

**Upgrading?** If an older hook is installed, pause the client first. Read [the upgrade steps](arbiter.md#upgrade-an-existing-gateway). Older versions could let ordinary edits through without asking. An upgrade of the Python package leaves existing hook files in place.

## Check which instructions Codex loads

[Codex reads project instructions](https://developers.openai.com/codex/guides/agents-md/) from the project root down to the folder where you start. An `AGENTS.override.md` file takes precedence over `AGENTS.md` in its own directory. Instructions closer to your working folder can take precedence over earlier ones.

In Codex CLI 0.179.0, run `codex debug prompt-input` locally from the folder where you plan to work. Its output can contain private instructions and environment details. Inspect it on your machine. Never paste the raw output into an issue.

In an offline test with the [README example](../README.md#give-your-agents-the-same-instructions), the command showed all three instructions and the protected path in both the Git root and a child directory. It showed the `MCP.md` link. The page contents were absent. Adding a root `AGENTS.override.md` replaced the root instructions in the prompt. Checking the prompt tells you what Codex received. Check the actual edits and test results too.

## Switch one on

First [enroll using a trusted terminal](arbiter.md#try-one-file-without-any-agent) on Linux or macOS. Choose one or more client tables. Write the shared `[arbiter]` and `[agents]` tables only once per profile.

```toml
[arbiter]
method = "webauthn"

[agents]
keep_out = [".github/workflows/", "LICENSE", "*.lock"]

[agents.hooks.codex]
write = true
```

Codex reads [`AGENTS.md`](https://developers.openai.com/codex/guides/agents-md/) directly, including when you [sign in with ChatGPT](https://developers.openai.com/codex/auth/). The `codex` table above adds a tool hook. Use `claude` or `gemini` for the other two clients. A profile can enable several.

1. Assign your trusted profile and run `repofiles diff` from the Git root. Inspect every change. Resolve manual steps first.
2. Start `repofiles arbiter listen` in a trusted terminal, then run `repofiles apply` in a second terminal. Check the plan in your browser before verifying it.
3. Review both files for each client, stage them and run `repofiles check`. A pack can check the files too. Run `repofiles doctor --repo .` on the machine where the client runs.
4. In a disposable project, [test every client](arbiter.md#test-every-client-you-enable). A file match cannot tell you whether a client called the hook or honored a refusal.

| Program | Table | The script | The entry |
|---|---|---|---|
| Codex CLI | `[agents.hooks.codex]` | `.codex/hooks/repofiles_gateway.py` | Under `hooks.PreToolUse` in `.codex/hooks.json` |
| Claude Code | `[agents.hooks.claude]` | `.claude/hooks/repofiles_gateway.py` | Under `hooks.PreToolUse` in `.claude/settings.json` |
| Gemini CLI | `[agents.hooks.gemini]` | `.gemini/hooks/repofiles_gateway.py` | Under `hooks.BeforeTool` in `.gemini/settings.json` |

All three clients use the same template with the program name and profile fingerprint filled in. They need a POSIX shell, Git and a trusted `python3` on PATH. Confirm that `python3 -I -c 'import repofiles, fido2'` succeeds using the client's own environment. The generated commands locate the Git root and quote it, including when the path has spaces. A missing root or interpreter returns exit code 2.

## What the hook decides

| Request | Decision |
|---|---|
| A protected path or exact tool name in `deny_tools` | Refuse without prompting. A passkey cannot override it. |
| A shell command, unknown tool, ambiguous target, outside path, link or malformed input | Refuse without prompting. Run tests separately in a trusted terminal or CI. |
| A recognized file operation inside this repo | Show the request, targets and repository context for a one-use decision. Recheck the plan and gateway files after verification. |
| No listener, No, a timeout, a changed request or an invalid response | Refuse. The next attempt needs its own decision. |

A bare `keep_out` name or glob matches a file name anywhere. A path is relative to the root. A trailing slash covers a directory and its contents. Matching ignores case. The gateway also refuses Git internals, client control directories, `.github/hooks/`, `.github/repofiles.json` and `.mcp.json`.

A refusal returns exit code 2 and a generic reason on standard error. An approved request returns 0 to let the client continue its own checks. The browser displays the exact request, which can contain sensitive input. `agents.after_edit` is available only for [Copilot](copilot.md#what-the-controls-cover).

## Your JSON file stays yours

`.claude/settings.json`, `.codex/hooks.json` and `.gemini/settings.json` may hold
settings of your own. `apply` adds one entry. It preserves the order and layout of your other keys and hooks.

- It puts the entry into the file in place, at the end of the list it belongs
  to. It preserves indentation and line endings. In a single-line file, the entry goes onto that line. Find the original in `repofiles/before/` in the Git common directory.
  When nothing has to change, the file is not touched.
- It recognizes current and earlier generated commands that name `repofiles_gateway.py`. A recognized entry can be updated in place.
- A comment, duplicate key, malformed structure or custom command that merely mentions the script may require manual review. `diff` shows the issue. Resolve it before applying. An unresolved manual step stops the entire guarded plan.
- A modified script is left for the owner to inspect. For these three clients, `apply --force` can propose a replacement with a backup. It still requires verified approval. Inspect the old contents first.

## What the switches do

The profile is TOML. `[agents]` controls rules and Markdown. A separate
`[agents.hooks.<program>]` table controls each gateway. The generated JSON
files register checks with clients. `.github/repofiles.json` is a snapshot
for checking a repo. Workflow YAML selects how CI runs. None of those files
grants a person or a program permission to bypass the host's controls.

The only accepted method is `method = "webauthn"` under `[arbiter]`. No MCP response grants permission. Older profiles and packs remain readable so you can inspect them and diagnose missing approval settings.

`write` means the same for every agent program, GitHub Copilot's included.

| The profile says | What it means | `apply` | `check` |
|---|---|---|---|
| `write = true` | Requires Arbiter | Installs the script and registration after approval | Fails without Arbiter or if either file is missing, changed or untracked |
| `write = false` | The gateway must be gone | Removes nothing. It says what is still there | Fails while the script or the entry is still in the repo. Passes once both are gone |
| No `write` setting | No installation requested | Leaves files in place and reports any remaining gateway | Fails if gateway parts remain. Otherwise no rule is run |

`apply` never deletes. To switch a gateway off, say `write = false`, take the
script and the entry out yourself, and `check` tells you when it is done. Changing a profile alone never removes installed files. A program with direct write access may still alter the hook or its registration.

## Codex CLI

```toml
[arbiter]
method = "webauthn"

[agents]
keep_out = ["LICENSE"]

[agents.hooks.codex]
write = true
```

Codex can send an `apply_patch` request containing several files. The gateway checks every recognized add, update, delete and move header. A single protected target refuses the entire patch. An unrecognized request, including a shell or MCP tool call, cannot be approved here.

**Project trust and hook trust are separate.** In an isolated Linux discovery test, Codex CLI 0.179.0 listed the generated hook only after the exact project was trusted. It still marked the hook untrusted. Inspect the command and script in `/hooks`. New or changed definitions need review. No agent turn was run in that test.

That version skipped the whole file when it contained a top-level `model` or `$schema` key. Repofiles now reports that conflict and leaves the file for you to review. Use only `hooks` and an optional text `description` at the top level. This check covers known conflicts and cannot validate every option in every client version.

The generated command requests `onFailure: "block"`. Check the [Codex changelog](https://learn.chatgpt.com/docs/changelog) and [hook guide](https://learn.chatgpt.com/docs/hooks). Some hosted tools never reach a local hook.

## Claude Code

```toml
[arbiter]
method = "webauthn"

[agents]
keep_out = ["LICENSE"]

[agents.hooks.claude]
write = true
```

The gateway recognizes `Read`, `Write`, `Edit`, `MultiEdit` and `NotebookEdit`. Claude Code must load the settings for this workspace. Inspect the project before granting trust. Declining folder trust can leave the project hook unused.

An earlier Linux trial with Claude Code 2.1.358 started in a child folder and wrote a protected file. A script that finds the root cannot help when the client never calls it. Open the root as the workspace and start a new session. `repofiles doctor --repo .` warns about child folders and mismatched `CLAUDE_PROJECT_DIR` values.

The entry requests `onFailure: "block"`. [Anthropic documents it](https://code.claude.com/docs/en/hooks) for 2.1.295 and later. Verify support in your installed client. Other tools may also read Claude settings. An unrecognized request is refused.

## Gemini CLI

```toml
[arbiter]
method = "webauthn"

[agents]
keep_out = ["LICENSE"]

[agents.hooks.gemini]
write = true
```

The gateway recognizes `read_file`, `write_file` and `replace`. Open the root, check folder trust and inspect the `repofiles-gateway` entry. Verify a refusal after any change to the command or client. The timeout in the generated Gemini entry is in milliseconds. Inspect the [Gemini CLI hook reference](https://geminicli.com/docs/hooks/reference/) for how your version treats errors.

## What the hooks do not cover

- A client might skip a hook because of trust, configuration, launch folder, version, a timeout or the type of tool. A hook cannot control a request it never receives.
- Arbiter allows up to 120 seconds for verification. The local script has a 135-second watchdog on supported POSIX hosts. The client entry requests 150 seconds. A client can impose its own limits or ignore an error. Test the actual client.
- A remote worker cannot ordinarily reach the local listener. Keep privileged work on a trusted host and restrict credentials separately.
- A program with direct write rights can change files without a hook. A different hook could modify input later. Check the actual result and protect important branches at the host.

**Historical scope.** Earlier Linux trials of Claude Code 2.1.358, Codex CLI 0.179.0 and Gemini CLI 0.72.1 exercised the older filters. They do not establish end-to-end enforcement of these approval gateways.

## Where the formats come from

- Claude Code: [hooks reference](https://code.claude.com/docs/en/hooks), [hooks guide](https://code.claude.com/docs/en/hooks-guide), [cloud environments](https://code.claude.com/docs/en/cloud-environments)
- Codex CLI: [hooks](https://learn.chatgpt.com/docs/hooks), [changelog](https://learn.chatgpt.com/docs/changelog), and the patch format in [its source](https://github.com/openai/codex/blob/main/codex-rs/apply-patch/src/parser.rs)
- Gemini CLI: [hooks](https://geminicli.com/docs/hooks/), [hooks reference](https://geminicli.com/docs/hooks/reference/), [trusted folders](https://geminicli.com/docs/cli/trusted-folders/)
- The two that also read Claude Code's file: [GitHub's hooks reference](https://docs.github.com/en/copilot/reference/hooks-reference) and [Grok Build's hooks page](https://docs.grok.com/build/agents-window/hooks)
