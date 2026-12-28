# The repofiles gateway for Claude Code, Codex and Gemini CLI

This page describes the **standard** gateway. The [optional Arbiter](arbiter.md) uses a different script, requires a trusted local Python 3.11+ installation with the extra, and refuses unsupported calls. Test the actual client before relying on either mode.

The repofiles gateway is a hook that an agent program asks before a tool call.
It can refuse the call. This page is about three programs: Claude Code, the
Codex CLI and Gemini CLI. GitHub Copilot's agent has [a page of its own](copilot.md).

**Historical tests of the standard scripts.** These hooks follow what Anthropic, OpenAI
and Google document on their own pages, read in December 2026. The tests feed
the hook made-up tool calls in the documented shape. Each hook was also tried
against the program itself, on Linux, in a scratch repo with made-up files:
Claude Code 2.1.358, Codex CLI 0.179.0 and Gemini CLI 0.72.1. Each refused an
edit to a protected file with the hook's own sentence and let an ordinary edit
through. Other versions and other systems were not tried. Try a hook in a test
repo first, as described below.

## Switch one on

Each program has a table of its own in the profile. Each is off until you switch it on.

```toml
[agents]
keep_out = [".github/workflows/", "LICENSE", "*.lock"]

[agents.hooks.claude]
write = true
deny_tools = ["WebFetch"]
```

Use `codex` or `gemini` in place of `claude` for the other two. A profile can
switch on several.

1. Run `repofiles diff` to see what would change, then `repofiles apply`.
2. Review the two files it names for each program (see the table below).
3. Stage both and run `repofiles check`. It checks that Git tracks both files
   and that they say what the profile says. A packed profile works too.
4. Ask the agent to change a harmless file that `agents.keep_out` protects.
   The hook should refuse. An unchanged file alone does not prove that a hook ran.

| Program | Table | The script | The entry |
|---|---|---|---|
| Claude Code | `[agents.hooks.claude]` | `.claude/hooks/repofiles_gateway.py` | Under `hooks.PreToolUse` in `.claude/settings.json` |
| Codex CLI | `[agents.hooks.codex]` | `.codex/hooks/repofiles_gateway.py` | Under `hooks.PreToolUse` in `.codex/hooks.json` |
| Gemini CLI | `[agents.hooks.gemini]` | `.gemini/hooks/repofiles_gateway.py` | Under `hooks.BeforeTool` in `.gemini/settings.json` |

The script is the same for all three, apart from three lines at its top: the
program's name, the paths of `agents.keep_out`, and that program's `deny_tools`.
It needs `python3` on the PATH, version 3.9 or later, and nothing else.

## What the hook decides

- A tool named in `deny_tools` is refused. The name must match exactly, in the
  program's own spelling.
- An edit made with one of the program's file tools is refused when its path
  matches `agents.keep_out`. Paths match as they do for
  [the Copilot hook](copilot.md#what-the-controls-cover): a bare name or glob
  anywhere, a path from the top, a folder ending in `/` with all that is in it,
  and capital letters do not count. A link is followed, so a link to a
  protected file is protected too.
- Everything else is let through: a tool the hook does not know, a shell
  command, a path outside the repo, and a call it cannot read.

To refuse, the script ends with exit code 2 and writes one sentence to standard
error. The sentence names the rule and says how to go on. To let a call through,
it ends with exit code 0 and prints nothing. It never prints or stores what the
program sent it.

`agents.after_edit` is not part of these three hooks. In this version only the
Copilot hook reads it.

## Your JSON file stays yours

`.claude/settings.json`, `.codex/hooks.json` and `.gemini/settings.json` may hold
settings of your own. `apply` adds one entry to the file and leaves the rest
as it is: every other key and every other hook, in the same order and in your
own layout.

- It puts the entry into the file in place, at the end of the list it belongs
  to. Every other letter of the file stays as you wrote it: your indentation,
  your line ends, your order. In a file that is all on one line, the entry
  goes onto that line. The file as it was is kept in `.git/repofiles/before/`.
  When nothing has to change, the file is not touched.
- It knows its own entry by the command, which names `repofiles_gateway.py`.
  When that entry differs from what the profile asks for, `apply` puts it right
  in the place it has, and changes nothing around it.
- Some files are left alone: a file that is not plain JSON, a file whose
  `hooks` are not in the shape the vendor documents, and a file that names the
  gateway's script more than once or beside a command of your own. A comment
  or a comma after the last item is enough. `apply` and `check` then say what
  is in the way and print the entry to add by hand. The script is still written.
- A script that is not as repofiles writes it is left alone, because somebody
  may have changed it by hand. `repofiles apply --force` replaces it and keeps
  a copy in `.git/repofiles/before/`.

## What the switches do

The profile is TOML. `[agents]` controls rules and Markdown. A separate
`[agents.hooks.<program>]` table controls each gateway. The generated JSON
files register checks with clients. `.github/repofiles.json` is a snapshot
for checking a repo. Workflow YAML selects how CI runs. None of those files
grants a person or a program permission to bypass the host's controls.

`arbiter` is a reserved top-level name. A comment is safe. Any attempt to
activate it is rejected. The gateways do not request human approval through MCP.

`write` means the same for every agent program, GitHub Copilot's included.

| The profile says | What it means | `apply` | `check` |
|---|---|---|---|
| `write = true` | The gateway must be in the repo | Writes the script and the entry | Fails when either is missing, changed or not in Git |
| `write = false` | The gateway must be gone | Removes nothing. It says what is still there | Fails while the script or the entry is still in the repo. Passes once both are gone |
| No `write` setting | No installation requested | Leaves files in place and reports any remaining gateway | Fails if gateway parts remain. Otherwise no rule is run |

`apply` never deletes. To switch a gateway off, say `write = false`, take the
script and the entry out yourself, and `check` tells you when it is done. A
changed profile alone never takes a gateway away, so an agent that can change
your profile can't switch its own guard off that way.

## Claude Code

```toml
[agents]
keep_out = ["LICENSE"]

[agents.hooks.claude]
write = true
```

- **How it asks.** Claude Code runs the entry before a tool call and writes the
  call to the script as JSON. The hook judges the file tools `Write`, `Edit` and
  `NotebookEdit`. It also knows `MultiEdit`, which Anthropic's pages call a
  legacy tool.
- **Once, for each developer.** Claude Code runs no hook from a settings file
  until the developer accepts its workspace trust dialog for the folder. In a
  run with `-p` it asks nobody and treats the folder as trusted.
- **Open the Git root as the workspace.** In a Claude Code 2.1.358 trial,
  a session started in a child folder wrote a protected file. A direct call
  to the hook in a child folder can find the script through Git. That only
  helps if the client actually calls the hook.
- Before starting a session, run `repofiles doctor --repo .` from the folder
  you plan to open. If it reports a child folder, open the Git root it prints
  and start a fresh session. A folder trust prompt alone does not establish
  which settings were loaded. Check the client and try a harmless refusal.
  [Claude Code hook environment](https://code.claude.com/docs/en/hooks)
- **When the hook fails.** A hook that crashes or runs out of time (600 seconds)
  lets the call through. Claude Code 2.1.295 and later can turn that round with
  `"onFailure": "block"` on the entry. repofiles does not write that key,
  because older versions do not know it. On Windows without Git Bash, Anthropic's
  page says a failing hook refuses the call instead.
- **In Anthropic's cloud.** Anthropic's page says a cloud session reads the
  hooks in the repo's `.claude/settings.json` when it started with one
  repository and none was added since. A thread in a project does not read them.
- **Other programs read this file.** GitHub Copilot's command line program and
  Grok Build both run the hooks in `.claude/settings.json`. So this entry can be
  run by a program it was not written for. The script lets through every call
  it cannot read, so that it does not stop their work. Copilot's program names
  the file in a field of its own, `path`, so this hook lets its edits through.
  To guard them, switch on Copilot's own hook too. The entry finds the script
  through `CLAUDE_PROJECT_DIR`. Grok Build's page says it sets that variable,
  and Copilot's program 1.0.126 set it in a trial. For a program that does not,
  the entry asks Git for the top of the repo.

## Codex CLI

```toml
[agents]
keep_out = ["LICENSE"]

[agents.hooks.codex]
write = true
```

- **How it asks.** Codex runs the entry before a shell command, a file edit, a
  call to an MCP tool and its other local tools. OpenAI's page says hosted
  tools, such as web search, do not pass through hooks. Every edit of a file
  arrives as the tool `apply_patch`, with the text of the patch. The hook reads
  each path from the lines `*** Add File:`, `*** Update File:`,
  `*** Delete File:` and `*** Move to:`. One protected path refuses the whole patch.
- **Once, for each developer.** Codex loads `.codex/hooks.json` only in a
  project the developer trusts. It then skips a new or changed hook until the
  developer has reviewed and trusted it in `/hooks`. Until then nothing is
  refused by this hook. Neither `repofiles check` nor `doctor` can verify that
  approval. The original CLI trial used temporary project trust and skipped
  the usual hook review for that one run. In normal use review both files
  in the exact project and inspect `/hooks`. See the [Codex hook guide](https://learn.chatgpt.com/docs/hooks).
- **It needs Git.** The entry finds the top of the repo with
  `git rev-parse --show-toplevel`, as the example on OpenAI's page does.
- **When the hook fails.** OpenAI's changelog says a failed hook stops the call
  only when the entry sets `"onFailure": "block"` (Codex 0.173.0). Its hooks
  page does not describe that key, and repofiles does not write it.
- **In OpenAI's cloud.** No. OpenAI's page says that with cloud orchestration
  no command hook from a repo runs.
- OpenAI's page also says that some tools can go round the hooks, and that
  hooks are "a useful guardrail, not a complete enforcement boundary".

## Gemini CLI

```toml
[agents]
keep_out = ["LICENSE"]

[agents.hooks.gemini]
write = true
```

- **How it asks.** Gemini CLI runs the entry before a tool call. The hook judges
  the file tools `write_file` and `replace`. The entry has the name
  `repofiles-gateway`. Google's page says a name identifies the hook in the
  logs and in the `/hooks` commands.
- **Once, for each developer.** Gemini CLI shows a warning the first time it
  meets a hook from a project, and again when the hook's name or command
  changes. Then it runs the hook. If you switched on its Trusted Folders
  feature, the folder must be trusted too, or Gemini CLI does not read
  `.gemini/settings.json` at all. Gemini CLI 0.72.1 did not start a run with
  `-p` in a folder that was not trusted.
- **How a refusal looks.** Gemini CLI shows a warning that the hook
  `repofiles-gateway` failed. The call is refused all the same, and the agent
  is given the hook's sentence.
- **Start at the top of the repo.** Gemini CLI reads `.gemini/settings.json`
  from the folder it is started in.
- **When the hook fails.** Any exit code other than 0 and 2 gives a warning, and
  the call goes through. Google's pages name no way to turn that round. The
  time limit is 60 seconds.
- **In Google's cloud.** Google's pages do not say.
- One of Google's examples has a comment inside the settings. repofiles reads
  the file as plain JSON, so it leaves a file with a comment alone and prints
  the entry to add by hand.

## What the hooks do not cover

- **Shell commands.** The hook does not judge what a shell command does. An
  agent can still change a protected file with `Bash` or `PowerShell` in Claude
  Code, `Bash` in Codex, or `run_shell_command` in Gemini CLI. You can name such
  a tool in `deny_tools`. That stops every use of it, running the tests included.
  The Copilot hook has the same limit.
- **A hook that fails.** A hook that crashes lets the call through: in Claude
  Code and Codex unless the entry says `"onFailure": "block"`, and in Gemini CLI
  always. Anthropic's page says the same of a hook that runs out of time. The
  pages of the other two do not say what happens then.
- **A script that is gone.** This is the one failure that refuses. When Python
  cannot open the script it ends with exit code 2, and all three programs read
  that code as a refusal. Every tool call that reaches the hook is then
  refused, with Python's message as the reason. Run `repofiles apply` to write
  the script again, or take the entry out. `repofiles check` says when Git does
  not track the script.
- **A session that starts in a subfolder.** A client can miss the root
  settings when launched below the Git root. Test the exact version and folder.
  A fallback inside a hook command only works once the client calls it.
  In Codex, check project trust for the actual root and review the hook
  separately. In Claude Code, an untrusted workspace can skip project settings.
- **The command in the entry.** It starts `python3` through the program's own
  shell. That was tried with all three programs on Linux, and on no other system. A
  Windows computer does not always have Python under the name `python3`, and
  then the hook fails as described above.
- **Paths outside the repo.** They are let through. Claude Code keeps a scratch
  folder outside the repo, and refusing it would stop ordinary work.
- **Calls the hook cannot read.** A call that names no path the script can
  read, and input that is not JSON, are let through in silence.
- **Its own files.** The hook does not protect its own script and entry unless
  you say so. Add `.claude/hooks/` and `.claude/settings.json`, or the same for
  the other programs, to `agents.keep_out`.

Keep branch protection, review and CI in place. The hook is one guard, at the
agent's tools. It does not replace the others.

## Where the formats come from

- Claude Code: [hooks reference](https://code.claude.com/docs/en/hooks), [hooks guide](https://code.claude.com/docs/en/hooks-guide), [cloud environments](https://code.claude.com/docs/en/cloud-environments)
- Codex CLI: [hooks](https://learn.chatgpt.com/docs/hooks), [changelog](https://learn.chatgpt.com/docs/changelog), and the patch format in [its source](https://github.com/openai/codex/blob/main/codex-rs/apply-patch/src/parser.rs)
- Gemini CLI: [hooks](https://geminicli.com/docs/hooks/), [hooks reference](https://geminicli.com/docs/hooks/reference/), [trusted folders](https://geminicli.com/docs/cli/trusted-folders/)
- The two that also read Claude Code's file: [GitHub's hooks reference](https://docs.github.com/en/copilot/reference/hooks-reference) and [Grok Build's hooks page](https://docs.grok.com/build/agents-window/hooks)
