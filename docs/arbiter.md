# Arbiter

Repofiles works with Git and Python alone. You can use the CLI with no coding agent, add a gateway for just the clients you use, or enable Arbiter for selected profiles even if you never use a coding agent.

**Arbiter asks the owner to approve one operation.** A gateway receives a description of a tool call. It cannot tell who is at the keyboard. A typed answer, a model verdict, a flag and an MCP response carry no authority here. With Arbiter enabled, an eligible action needs a fresh WebAuthn response from an enrolled credential with user verification. The ordinary profile restrictions still apply.

## What you see

The test asks to create one file. Read the location, branch, current revision, profile, file mode and contents. Scroll through the exact request and expand the scope. Decline anything unexpected or too large to review.

[![One request to create APPROVED.txt. No has keyboard focus.](images/arbiter/request.png)](images/arbiter/request.png)

| Declined | Verified | Expired |
|---|---|---|
| [![No approval was sent](images/arbiter/declined.png)](images/arbiter/declined.png) | [![The response was verified. Check the terminal.](images/arbiter/verified.png)](images/arbiter/verified.png) | [![The two-minute window closed without approval](images/arbiter/expired.png)](images/arbiter/expired.png) |
| No leaves the action unapproved. | Yes starts the passkey check. Read the command result too. | Silence leaves the action unapproved. Start a new request. |

These are desktop and narrow browser views from isolated Chromium tests with a virtual authenticator. The browser or operating system displays its own passkey prompt. The test used a fresh request after No and a separate run for expiry. A screenshot of a verified response alone cannot establish that the requested change happened.

## Try one file without any agent

Use a trusted Linux or macOS account with Git, Python 3.11 or later, and a local browser with WebAuthn support. The approval feature requires POSIX permissions and Unix sockets. Keep the browser, terminal, package installation, settings and enrolled public record under your control. Do this on a trusted machine, outside a session controlled by an agent.

Start at the root of a trusted source checkout containing this feature. Choose a fresh parent directory outside Git with a short path. The commands below create a unique test area, install the optional dependency into a new environment and print the area for your second terminal. Installation may download build tools and dependencies.

```bash
umask 077
trial="$(mktemp -d)" && trial="$(cd "$trial" && pwd -P)"
python3 -m venv "$trial/venv"
. "$trial/venv/bin/activate"
python3 -m pip install '.[arbiter]'
export REPOFILES_HOME="$trial/settings"
export REPOFILES_ARBITER_HOME="$trial/owner"
printf '%s\n' "$trial"
repofiles init
repofiles arbiter enroll
```

Open the short-lived localhost links from this terminal on the same machine. Choose a security key that supports user verification if you want a physical authenticator. First register, then prove you can use the new credential. This creates a real test passkey in the authenticator. Do not share the links or enter a PIN in a terminal or chat. The browser or authenticator handles verification. Avoid real project data in a trial.

In the same terminal, create a disposable repository and give it one rule. The profile is TOML. The file template and profile are new, private test files. Stop if any step fails.

```bash
repofiles arbiter status
git init -q -b main "$trial/sandbox"
cd "$trial/sandbox"
mkdir -p "$REPOFILES_HOME/profiles/confirmation/files"
printf '%s\n' 'I approved this one Repofiles test file.' > "$REPOFILES_HOME/profiles/confirmation/files/approved.txt"
printf '%s\n' '[arbiter]' 'method = "webauthn"' '' '[files.copy]' '"APPROVED.txt" = "approved.txt"' > "$REPOFILES_HOME/profiles/confirmation/profile.toml"
repofiles use confirmation
repofiles diff
repofiles arbiter listen
```

Once the listener is ready, open a second trusted terminal on this machine. Run the next line by itself, then paste the absolute trial directory printed earlier and press Enter. Both terminals must point at the same installation and the same separate settings.

```bash
read -r trial
```

Run the following in terminal two after entering the directory.

```bash
. "$trial/venv/bin/activate"
export REPOFILES_HOME="$trial/settings"
export REPOFILES_ARBITER_HOME="$trial/owner"
cd "$trial/sandbox"
repofiles apply
```

1. Open the new link from the first terminal and choose **No**. Both commands should refuse. In terminal two, run `git status --short`. The test file should be absent.
2. Start `repofiles arbiter listen` again in terminal one. Run `repofiles apply` again in terminal two. Review the fresh request, choose **Yes** and verify with your authenticator.
3. In terminal two, compare the result with the original input. The comparison should exit successfully. Only the intended file should be untracked. A further apply should print that there is nothing to change.

```bash
cmp "$REPOFILES_HOME/profiles/confirmation/files/approved.txt" APPROVED.txt
git status --short
repofiles apply
```

For a timeout test, leave the first request unanswered for two minutes in a fresh sandbox. Closing the page or cancelling verification sends no approval. The terminal may continue waiting until the deadline. No listener means immediate refusal. A verified browser response can still be rejected if the plan changed.

## Choose the profiles and clients

In your own `profile.toml` add the following table once. Alternatively, uncomment the inline `arbiter` setting at the top of a fresh profile. Check inherited settings with `repofiles show`. Omitting the setting in a child profile does not cancel a setting inherited from a parent.

```toml
[arbiter]
method = "webauthn"
```

That is the only supported method. The root name stays reserved. No client is selected by this table. Enable each gateway separately with its own `write = true`. Read [the three CLI hook formats](agents.md) and [the Copilot format](copilot.md) for file locations.

| Operation in a guarded profile | Scope of the decision |
|---|---|
| `apply`, including `--force` | The file and Git configuration plan. Unresolved manual steps stop the guarded apply. A no-op needs no approval. |
| `pack` | The destination and proposed bytes. Inspect packs for private commands or values before sharing. |
| `github --apply`, including `--yes` | The repository and planned API changes. A ruleset update can replace a whole policy. Incomplete reads stop the plan. If a write times out, check the server and compare again before retrying. |
| `use` | Replacing an existing guarded assignment. Initial setup and edits to settings on disk require a trusted owner. |
| `check --run` | The selected profile's check commands. Packs and overrides cannot supply approved commands in this mode. Inspect the code the commands run. |
| Installed Git hooks | Pre-commit shows staged object IDs and paths. Pre-push shows destination and ref updates. Check the actual staged diff before approving. Message validation runs separately. |
| Installed client hooks | Recognized file calls, including supported reads, show the submitted input and targets. Protected paths, forbidden tools, shell requests and unsupported calls are refused. |

### Test every client you enable

The four adapters use the same decision rule with different event formats. In the field, clients can discover hooks in different places or treat failures differently.

1. Put a trusted `python3` with the extra installed first on the client's PATH. The generated scripts run `python3 -I`. Verify that `python3 -I -c 'import repofiles, fido2'` succeeds there. Keep the same settings and approval directory in both processes.
2. Start at the Git root. Run `repofiles diff`, inspect the plan, apply it with the listener and inspect the files. Stage only the intended files. Run `repofiles doctor --repo .` and `repofiles check`. Review the hook in the client before trusting it.
3. In an isolated repository try a protected file, an allowed file with no listener, an explicit No, a timeout and a fresh verified Yes. Check both the client's decision and the actual file after each case. Repeat from any subfolder you intend to use. Never assume the client found a hook simply because its script can find the repository.
4. If a client misses a hook or allows a refused call, keep it away from sensitive work until that specific version and configuration pass. Do not silently remove the hook. When switching a gateway off, review the remaining script and registration by hand.

The guarded scripts pin the profile fingerprint. Recheck and regenerate them after a profile change. Standard Git hooks in `.git/hooks` are local to a clone. A custom `core.hooksPath` or an existing hook needs manual integration. Preserve current checks and use `--require-arbiter` with a trusted installation for guarded hooks. Verify the actual active hooks before relying on them. The local listener is unavailable to ordinary cloud jobs.

## What you still have to protect

- **First enrollment.** Only enroll on a trusted machine. The local record under `REPOFILES_ARBITER_HOME` (default `~/.config/repofiles-arbiter`) contains public credential data, a random account identifier and a port. Keep the directory private, outside Git and outside the profile directory. Never commit it. Record the public fingerprint independently. A second credential requires `repofiles arbiter add-key` and approval from an existing key. Arrange a backup before losing the first one. There is no unattended recovery override.
- **Each approval.** A one-use challenge binds a random nonce, expiry, enrollment, operation, repository context, rules and details. Both the listener and the requesting command verify the response. The requesting command checks the plan again. A stale, changed, invalid or absent response grants nothing. Large messages are rejected. A verified credential does not certify which hardware was used, who read the page, or what they understood.
- **Your machine.** A process with the same permissions may be able to replace the program, enrollment, profiles or hooks, simulate a browser, or write files directly. The local listener alone cannot protect against a hostile operator with those privileges. For independent enforcement, keep sensitive rights and the final write or publication step under separate control.
- **The actual effect.** Git and client hooks only see requests delivered to them. They cannot guarantee what a client later executes. Changes across multiple files or remote settings can fail partway. Review the result. Protect remotes with server-side rules and keep release approval separate.

See the [WebAuthn specification](https://www.w3.org/TR/webauthn-3/), [Yubico verification API](https://developers.yubico.com/python-fido2/API_Documentation/autoapi/fido2/server/index.html) and [MCP elicitation security considerations](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation#security-considerations).
