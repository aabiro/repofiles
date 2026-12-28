# Every setting

A profile is a folder with a `profile.toml`. Check inherited settings too. Merge conflicts and leftover gateway files can still be reported when a setting is absent. This page is written from the code by `docs/make_settings.py`.

Tables add up when profiles are put together, lists get longer, and for everything else the later profile wins.

## Profile

| Setting | Kind | What it does | Used by |
|---|---|---|---|
| `about` | text | One line on what the profile is for | - |
| `extends` | list | Profiles to build on. Later ones win | - |
| `replace` | list | Lists to start afresh instead of adding to, such as `commits.types` | - |

## Git

| Setting | Kind | What it does | Used by |
|---|---|---|---|
| `git.default_branch` | text | The main branch | check |
| `git.hooks` | yes/no | Install the commit-msg, pre-commit and pre-push hooks | apply |
| `git.config` | table | Git settings for this repo only, such as `"pull.rebase" = "true"` | check, apply |

## Branches

| Setting | Kind | What it does | Used by |
|---|---|---|---|
| `branches.protected` | list | Branches the push rules guard. `*` works | hooks |
| `branches.direct_push` | yes/no | Allow pushing straight to a protected branch | hooks |
| `branches.force_push` | yes/no | Allow rewriting a protected branch | hooks |
| `branches.name` | pattern | What a branch name must look like | check, hooks |

## Commits

| Setting | Kind | What it does | Used by |
|---|---|---|---|
| `commits.style` | text | `conventional` (feat: add login) or `free` | check, hooks |
| `commits.types` | list | Allowed types for the conventional style | check, hooks |
| `commits.scopes` | list | Allowed scopes. Empty allows any | check, hooks |
| `commits.subject_max` | number | Longest first line, in characters | check, hooks |
| `commits.no_final_period` | yes/no | No full stop at the end of the first line | check, hooks |
| `commits.body_required` | yes/no | Ask for an explanation under the first line | check, hooks |
| `commits.ticket` | pattern | Something every message must mention, such as `[A-Z]+-\d+` | check, hooks |
| `commits.trailers` | list | Lines every message must end with, such as `Reviewed-by` | check, hooks |
| `commits.forbid` | patterns | Patterns no message may contain | check, hooks |
| `commits.signed` | yes/no | Every commit is signed | check, hooks |
| `commits.signoff` | yes/no | Every message has a Signed-off-by line | check, hooks |
| `commits.email` | pattern | What the author's email must look like | check, hooks |

## Files

| Setting | Kind | What it does | Used by |
|---|---|---|---|
| `files.required` | list | Files that must exist. `A\|B` accepts either | check |
| `files.forbidden` | list | Files that must not be committed | check, hooks |
| `files.ignored` | list | Files Git must ignore, such as `.env` | check |
| `files.max_mb` | number | Largest file, in megabytes | check, hooks |
| `files.line_endings` | text | `lf` or `any` | check |
| `files.final_newline` | yes/no | Text files end with a new line | check |
| `files.copy` | table | Starter files to put in the repo: `"where" = "file in the profile's files folder"` | apply |

## Readme

| Setting | Kind | What it does | Used by |
|---|---|---|---|
| `readme.sections` | list | Headings the README must have | check |

## Secrets

| Setting | Kind | What it does | Used by |
|---|---|---|---|
| `secrets.scan` | yes/no | Look for passwords and keys | check, hooks |
| `secrets.allow` | patterns | Patterns for lines that are safe, such as test keys | check, hooks |

## Checks

| Setting | Kind | What it does | Used by |
|---|---|---|---|
| `checks` | table | Your own commands. See Checks below | check --run, hooks |

## Agents

| Setting | Kind | What it does | Used by |
|---|---|---|---|
| `agents.rules` | list | Rule pages from the profile's `agents` folder | agents, apply |
| `agents.write` | yes/no | Keep a block of rules in AGENTS.md | apply |
| `agents.claude` | yes/no | Keep a CLAUDE.md that points to AGENTS.md | apply |
| `agents.read_first` | list | Pages an agent reads before it starts | check, agents |
| `agents.keep_out` | list | Paths to ask about in AGENTS.md, and to refuse in the hooks you switch on | agents, apply, check |
| `agents.after_edit` | list | What an agent hears back after an edit: `python-syntax`, `trailing-whitespace`. So far only the Copilot hook does this | apply, check |
| `agents.hooks` | table | Hooks an agent program asks before each tool call, one table for each program. See Agent hooks below | apply, check |
| `agents.max_words` | number | Longest AGENTS.md, in words | check |

## CI

| Setting | Kind | What it does | Used by |
|---|---|---|---|
| `ci.workflows` | list | Workflow files that must exist, such as `ci.yml` | check |
| `ci.pinned_actions` | yes/no | Actions are pinned to a full commit, not a tag | check |
| `ci.permissions` | yes/no | Every workflow says what it may do | check |
| `ci.timeouts` | yes/no | Every job has a time limit | check |
| `ci.no_pull_request_target` | yes/no | Never use `pull_request_target`, which hands secrets to strangers' code | check |

## Deps

| Setting | Kind | What it does | Used by |
|---|---|---|---|
| `deps.lockfile` | yes/no | A lockfile is committed next to the package file | check |
| `deps.updates` | yes/no | Dependabot or Renovate is set up | check |

## Releases

| Setting | Kind | What it does | Used by |
|---|---|---|---|
| `releases.tag` | pattern | What a release tag must look like | check, hooks |
| `releases.changelog` | yes/no | CHANGELOG.md mentions the latest tag | check |
| `releases.signed_tags` | yes/no | Release tags are signed | check |

## Github

| Setting | Kind | What it does | Used by |
|---|---|---|---|
| `github.repo` | table | Repo settings, by GitHub's own names. See GitHub below | github |
| `github.topics` | list | Topics | github |
| `github.security` | table | Security features to turn on or off | github |
| `github.actions` | table | What Actions may do | github |
| `github.labels` | table | Labels: `"bug" = { color = "d73a4a", about = "..." }` | github |
| `github.rulesets` | table | Branch and tag rules. See Rulesets below | github |

### One check

```toml
[checks.test]
run = "python -m pytest -q"
when = ["pre-push", "ci"]
minutes = 5
```

| Setting | Kind | What it does |
|---|---|---|
| `run` | text | The command, from the top of the repo |
| `when` | list | Any of `pre-commit`, `pre-push`, `ci`. The default is `ci` |
| `folder` | text | Run it in this folder |
| `minutes` | number | Time limit. The default is 10 |
| `about` | text | A note for people and agents |

### Agent hooks

Every enabled gateway requires a fresh [Arbiter](arbiter.md) decision per eligible action. The base CLI works with no gateway. A profile can serve any number of repos, and one repo can select several profiles. Check the combined settings with `repofiles show`.

```toml
[arbiter]
method = "webauthn"

[agents]
keep_out = [".github/workflows/", "LICENSE"]

[agents.hooks.codex]
write = true
```

This example enables only the Codex gateway. `agents.keep_out` applies across clients. Only Copilot currently uses `agents.after_edit`. Set a separate table under `agents.hooks` for each client. Use `codex` for Codex CLI, `claude` for Claude Code, `gemini` for Gemini CLI and `copilot` for [GitHub Copilot](copilot.md). [Check what each CLI hook covers](agents.md).

| Setting | Kind | What it does |
|---|---|---|
| `write` | yes/no | `true` requires Arbiter and verified approval to install the gateway. With `false`, remove it yourself. `check` fails until it is gone. If omitted, the hook stays in place and `check` fails if any of its parts remain |
| `deny_tools` | list | Tools this program may not use at all. Exact names, in the program's own spelling |

Version 0.2.0 wrote these under `[copilot]`, as `generate_hooks`, `deny` and `after_edit`. Repofiles still reads that spelling. Enabling a gateway also requires Arbiter.

### Rulesets

```toml
[github.rulesets.main]
match = ["default"]
pull_request = true
approvals = 1
block_force_push = true
```

| Setting | Kind | What it does |
|---|---|---|
| `target` | text | `branch` or `tag` |
| `match` | list | Branches or tags. `default` means the main branch |
| `pull_request` | yes/no | Changes need a pull request |
| `approvals` | number | Approvals needed |
| `code_owners` | yes/no | A code owner must approve |
| `fresh_approvals` | yes/no | New commits cancel old approvals |
| `last_push_approval` | yes/no | Someone else approves the last push |
| `threads_resolved` | yes/no | Review comments must be resolved |
| `merge_methods` | list | `merge`, `squash`, `rebase` |
| `status_checks` | list | Checks that must pass |
| `up_to_date` | yes/no | The branch must be up to date first |
| `linear` | yes/no | No merge commits |
| `signed` | yes/no | Commits must be signed |
| `block_force_push` | yes/no | No rewriting history |
| `block_delete` | yes/no | No deleting |
| `block_create` | yes/no | Only people who may bypass can create one |
| `block_update` | yes/no | Only people who may bypass can change one |
| `admins_bypass` | yes/no | Repo admins can go around this rule |
| `on` | yes/no | Off keeps the rule saved but not enforced |

### GitHub

`github.repo` takes these, by GitHub's own names: `description`, `homepage`, `has_issues`, `has_projects`, `has_wiki`, `has_discussions`, `is_template`, `allow_squash_merge`, `allow_merge_commit`, `allow_rebase_merge`, `allow_auto_merge`, `delete_branch_on_merge`, `allow_update_branch`, `squash_merge_commit_title`, `squash_merge_commit_message`, `merge_commit_title`, `merge_commit_message`, `allow_forking`, `web_commit_signoff_required`.

It refuses `name`, `visibility`, `private`, `archived` and `default_branch`, so a profile can never publish, close or rename a repo.

| `github.security` | What it does |
|---|---|
| `secret_scanning` | Find keys that were pushed |
| `secret_scanning_push_protection` | Stop keys before they are pushed |
| `dependabot_alerts` | Warn about unsafe packages |
| `dependabot_fixes` | Open pull requests that fix them |
| `private_vulnerability_reporting` | Let people report a problem in private |

| `github.actions` | What it does |
|---|---|
| `enabled` | Actions can run |
| `allowed_actions` | `all`, `local_only` or `selected` |
| `sha_pinning_required` | Actions must be pinned to a full commit |
| `default_workflow_permissions` | `read` or `write` |
| `can_approve_pull_request_reviews` | Actions can approve pull requests |

### Files you copy in

Gateway scripts and their registration files are reserved. Use `agents.hooks` to manage them.

These words are filled in: `{{repofiles.repo}}`, `{{repofiles.owner}}`, `{{repofiles.branch}}`, `{{repofiles.year}}`.

## Optional integrations

The shared `agents` starter enables `AGENTS.md`. Codex reads it directly. Set `claude = true` in `[agents]` only to add an import in `CLAUDE.md`. Gateways have separate switches.

Use the top-level table below once, directly or by inheritance. Without it, the profile can only be used with all gateways off.

| Table | Supported setting | Effect |
|---|---|---|
| `[arbiter]` | `method = "webauthn"` | [One-use approval](arbiter.md) for supported actions. No model, MCP or timeout approval |
