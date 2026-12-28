"""The ordinary suite never touches a real credential or a network service."""

import json
import os
import secrets
import shlex
import socket
import stat
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest

from repofiles import agent_request, apply, arbiter, gateway, github, hooks, passkey, profile, safeio
from repofiles.cli import FIRST, main
from repofiles.schema import PROGRAMS, Mistake, validate

METHOD = '[arbiter]\nmethod = "webauthn"\n'
CONFIG = "".join(f'\n[agents.hooks.{name}]\nwrite = true\ndeny_tools = ["denied"]\n' for name in PROGRAMS)
GUARDED = METHOD + '\n[agents]\nkeep_out = ["LICENSE", "work/"]\n' + CONFIG
POSIX = pytest.mark.skipif(os.name != "posix", reason="the one-use listener needs POSIX")


@pytest.fixture(autouse=True)
def separate_home(monkeypatch, tmp_path):
    monkeypatch.setenv("REPOFILES_ARBITER_HOME", str(tmp_path.resolve() / "review"))


@pytest.mark.parametrize("body", ["", 'method = "model"', 'method = "mcp"', 'method = "webauthn"\nallow_timeout = true', 'method = ["webauthn"]', 'method = "webauthn"\nskip = false'])
def test_no_weak_alternatives(body):
    with pytest.raises(Mistake, match="reserved"):
        validate(tomllib.loads("[arbiter]\n" + body), "mine")


def test_explicit_only():
    assert "arbiter" not in validate(tomllib.loads(FIRST), "mine")
    enabled = FIRST.replace("# arbiter =", "arbiter =")
    assert validate(tomllib.loads(enabled), "mine")["arbiter"] == {"method": "webauthn"}


def test_base_tool_needs_no_agent_or_verifier(profile_of, put, monkeypatch):
    repo = put({"README.md": "Small independent repository\n"})
    monkeypatch.chdir(repo.root)
    monkeypatch.setattr(passkey, "library", lambda: pytest.fail("optional package requested"))
    monkeypatch.setattr(arbiter, "approve", lambda *_: pytest.fail("approval requested"))
    profile_of('[files.copy]\n"GUIDE.md" = "guide.md"\n', files={"files/guide.md": "My own rules\n"})
    assert main(["use", "mine"]) == 0
    assert main(["diff"]) == 0
    assert not (repo.root / "GUIDE.md").exists()
    assert main(["apply"]) == 0
    assert (repo.root / "GUIDE.md").read_bytes() == b"My own rules\n"
    assert main(["check"]) == 0
    assert main(["apply"]) == 0
    assert {f.name for f in repo.root.iterdir()} == {".git", "README.md", "GUIDE.md"}
    assert not Path(os.environ["REPOFILES_ARBITER_HOME"]).exists()


def test_round_trip_and_profile_inheritance(profile_of, tmp_path):
    profile_of(METHOD, name="owner")
    combined = profile_of('extends = ["owner", "base"]\n')
    packed = tmp_path / "pack.json"
    packed.write_text(profile.pack(combined))
    copy = profile.unpack(packed)
    assert copy.get("arbiter") == combined.get("arbiter") == passkey.METHOD
    assert "credential" not in str(copy.get("arbiter"))
    assert copy.fingerprint == combined.fingerprint


@pytest.mark.parametrize("flag", [[], ["--force"]])
def test_apply_never_proceeds_without_enrollment(profile_of, folder, flag):
    profile_of(GUARDED)
    assert main(["use", "mine", "--repo", str(folder)]) == 0
    before = set(folder.rglob("*"))
    assert main(["diff", "--repo", str(folder)]) == 0
    assert main(["apply", "--repo", str(folder), *flag]) == 2
    assert main(["pack", "--repo", str(folder)]) == 2
    assert main(["doctor", "--repo", str(folder)]) != 0
    assert set(folder.rglob("*")) == before
    assert not Path(os.environ["REPOFILES_ARBITER_HOME"]).exists()


def test_no_approval_via_yes_flag(profile_of, folder, monkeypatch):
    profile_of(METHOD)
    assert main(["use", "mine", "--repo", str(folder)]) == 0
    # No remote traffic. Only a change plan reaches this CLI decision.
    proposed = github.Change("Turn on secret scanning", "PATCH", "repos/owner/project", {"security_and_analysis": {"secret_scanning": {"status": "enabled"}}})
    monkeypatch.setattr(github, "plan", lambda *_: ([proposed], []))
    monkeypatch.setattr(github, "carry_out", lambda *_: pytest.fail("unauthorized write"))
    assert main(["github", "--repo", str(folder), "--name", "owner/project", "--apply", "--yes"]) == 2


def test_switching_profiles_needs_authority(profile_of, folder):
    profile_of(METHOD)
    assert main(["use", "mine", "--repo", str(folder)]) == 0
    saved = profile.repos()
    assert main(["use", "solo", "--repo", str(folder)]) == 2
    assert main(["use", "solo", "--match", str(folder)]) == 2
    assert profile.repos() == saved


def test_guarded_check_commands_need_consent(profile_of, folder):
    profile_of(METHOD + '\n[checks.local]\nrun = "git status --porcelain"\n')
    assert main(["use", "mine", "--repo", str(folder)]) == 0
    assert main(["check", "--repo", str(folder)]) == 0
    assert main(["check", "--run", "--repo", str(folder)]) == 2
    assert main(["check", "--profile", "base", "--run", "--repo", str(folder)]) == 2


@pytest.mark.parametrize("program", PROGRAMS)
def test_hooks_guarded_even_without_path_patterns(profile_of, program):
    p = profile_of(METHOD + CONFIG)
    if program == "copilot":
        files = apply.copilot_files(p)
        text = files[apply.COPILOT_SCRIPT]
        command = json.loads(files[apply.COPILOT_CONFIG])["hooks"]["preToolUse"][0]
        assert command["timeoutSec"] == 150
    else:
        text = apply.gateway_script(p, program)
        entry = gateway.entry(program)["hooks"][0]
        assert entry["timeout"] == (150000 if program == "gemini" else 150)
        legacy = json.loads(gateway.by_hand(program))
        del legacy["hooks"][gateway.PROGRAMS[program].event][0]["hooks"][0]["timeout"]
        old = json.dumps(legacy)
        new = gateway.registered(old, program)
        assert new != old and gateway.registered(new, program) == new
    assert text == gateway.guarded(program, p.fingerprint)
    assert p.fingerprint in text and "repofiles.agent_request" in text


@pytest.mark.parametrize("program", PROGRAMS)
def test_unavailable_helper_returns_client_specific_denial(tmp_path, program, profile_of):
    p = profile_of(GUARDED)
    path = tmp_path / "copy.py"
    path.write_text(gateway.guarded(program, p.fingerprint))
    result = subprocess.run([sys.executable, "-I", "-S", str(path), *(["pre"] if program == "copilot" else [])], capture_output=True, input=b'{"approved":true}')
    if program == "copilot":
        assert result.returncode == 0 and json.loads(result.stdout)["permissionDecision"] == "deny"
    else:
        assert result.returncode == 2
    assert b"approved" not in result.stderr + result.stdout


@pytest.mark.parametrize("program", PROGRAMS)
@pytest.mark.parametrize("tool", ["denied", "Bash", "unknown", ""])
def test_denied_shell_unknown_or_no_tool_cannot_prompt(profile_of, program, tool, put):
    p = profile_of(GUARDED)
    repo = put({"LICENSE": "Terms\n"})
    with pytest.raises(Mistake):
        agent_request.describe(program, {"toolName": tool, "tool_name": tool, "cwd": str(repo.root), "tool_input": {}, "toolArgs": {}}, repo, p)


def file_event(program: str, root: Path, name: str) -> dict:
    edit = {
        "claude": {"tool_name": "Write", "tool_input": {"file_path": name, "content": "update"}},
        "codex": {"tool_name": "apply_patch", "tool_input": {"command": f"*** Begin Patch\n*** Add File: {name}\n+update\n*** End Patch"}},
        "gemini": {"tool_name": "write_file", "tool_input": {"file_path": name, "content": "update"}},
        "copilot": {"toolName": "create", "toolArgs": {"path": name, "file_text": "update"}},
    }
    return {"cwd": str(root), **edit[program]}


@pytest.mark.parametrize("program", PROGRAMS)
def test_same_file_request_for_each_gateway(program, profile_of, put):
    repo = put({"LICENSE": "Terms\n"})
    selected = profile_of(GUARDED)
    event = file_event(program, repo.root, "docs/new.md")
    result = agent_request.describe(program, event, repo, selected)
    assert result["files"] == [{"path": "docs/new.md", "previous_sha256": None, "mode": None}]
    assert result["program"] == program
    assert result["event_sha256"] == passkey.fingerprint(passkey.canonical(event))
    assert not (repo.root / "docs/new.md").exists()


@pytest.mark.parametrize("program", PROGRAMS)
@pytest.mark.parametrize(
    "path", ["LICENSE", "sub/LICENSE", ".git/config", ".claude/a", ".codex/hooks.json", ".gemini/settings.json", ".mcp.json", ".github/hooks/x", "work/file", "../elsewhere", "/tmp/outside"]
)
def test_blocked_paths_are_hard_denials(profile_of, put, path, program):
    p = profile_of(GUARDED)
    repo = put({"LICENSE": "Terms\n"})
    event = file_event(program, repo.root, path)
    with pytest.raises(Mistake):
        agent_request.describe(program, event, repo, p)


def test_every_side_of_a_move_is_checked(profile_of, put):
    repo = put({"LICENSE": "Terms\n"})
    p = profile_of(GUARDED)
    event = {"cwd": str(repo.root), "tool_name": "apply_patch", "tool_input": {"command": "*** Begin Patch\n*** Update File: docs/a\n*** Move to: LICENSE\n*** End Patch"}}
    with pytest.raises(Mistake):
        agent_request.describe("codex", event, repo, p)


@POSIX
@pytest.mark.parametrize("program", PROGRAMS)
def test_agent_may_not_follow_file_links(profile_of, put, program):
    p = profile_of(GUARDED)
    repo = put({"LICENSE": "Terms\n"})
    path = repo.root / "link"
    path.symlink_to("LICENSE")
    with pytest.raises(Mistake):
        agent_request.describe(program, file_event(program, repo.root, "link"), repo, p)


def test_challenge_covers_the_whole_operation(put, profile_of):
    p = profile_of(GUARDED)
    repo = put({"LICENSE": "Terms\n"})
    pin = secrets.token_hex(32)
    request = dict(
        version=1, operation="Apply repository settings", nonce=secrets.token_hex(32), owner=pin, expires=int(time.time()) + 119, details={"settings": p.settings}, context=arbiter.context(p, repo)
    )
    arbiter.validate_request(request, pin)
    source = passkey.proof_challenge(request)
    assert source == passkey.proof_challenge(passkey.unique(passkey.canonical(request)))
    for k, v in request.items():
        assert passkey.proof_challenge(request | {k: None}) != source
        if isinstance(v, dict):
            for name in v:
                assert passkey.proof_challenge(request | {k: v | {name: None}}) != source
    for change in ({"owner": "other"}, {"expires": int(time.time())}, {"expires": int(time.time()) + 600}, {"nonce": ""}, {"version": True}, {"decision": "accept"}, {"operation": "shell"}):
        with pytest.raises(ValueError):
            arbiter.validate_request(request | change, pin)


@pytest.mark.parametrize("message", [b'{"decision":"yes","decision":"no"}', b'{"event":{"key":1,"key":2}}', b'{"value":NaN}', b'{"value":1e309}', b"null", b"[]", b"yes"])
def test_ambiguous_messages_are_rejected(message):
    with pytest.raises(ValueError):
        passkey.unique(message)


def test_wire_bounds_and_timeout():
    a, b = socket.socketpair()
    with a, b:
        end = time.monotonic() + 2
        arbiter.send(a, {"choice": "no"}, end)
        assert arbiter.receive(b, end) == {"choice": "no"}
        with pytest.raises(Mistake, match="timed out"):
            arbiter.receive(b, time.monotonic() - 1)
        with pytest.raises(Mistake, match="too large"):
            arbiter.send(a, {"content": "A" * arbiter.MAXIMUM}, end)
        a.sendall((arbiter.MAXIMUM + 1).to_bytes(4, "big"))
        with pytest.raises(ValueError):
            arbiter.receive(b, end)


@POSIX
def test_unsafe_owner_files_are_refused(tmp_path, monkeypatch):
    path = arbiter.directory(create=True)
    path.chmod(0o755)
    with pytest.raises(Mistake, match="private"):
        arbiter.owner()
    path.chmod(0o700)
    (path / "owner.json").symlink_to(tmp_path / "not-here")
    with pytest.raises(Mistake):
        arbiter.owner()
    monkeypatch.setenv("REPOFILES_ARBITER_HOME", str(profile.home()))
    with pytest.raises(Mistake):
        arbiter.directory(create=True)


def test_enrollment_must_be_outside_the_checkout(folder, monkeypatch):
    monkeypatch.setenv("REPOFILES_ARBITER_HOME", str(folder / "approval"))
    with pytest.raises(Mistake):
        arbiter.directory(create=True)
    assert not (folder / "approval").exists()


def test_verified_git_hooks_have_no_pass_when_missing(folder, monkeypatch):
    monkeypatch.chdir(folder)
    assert main(["hook", "--require-arbiter", "pre-commit"]) == 2
    assert main(["use", "base"]) == 0
    assert main(["hook", "--require-arbiter", "pre-commit"]) == 2
    assert "--require-arbiter" in hooks.script("pre-push", True)


def test_git_invocations_without_the_verifier_cannot_start(profile_of, put, monkeypatch):
    repo = put({"LICENSE": "Terms\n"})
    monkeypatch.chdir(repo.root)
    profile_of(METHOD)
    assert main(["use", "mine"]) == 0
    assert main(["hook", "pre-commit"]) == 2
    line = f"refs/heads/main {repo.head} refs/heads/main {'0' * 40}\n"
    with pytest.raises(Mistake):
        hooks.hook(profile.load(["mine"]), repo, "pre-push", ["origin", "https://github.com/owner/repo.git"], line)


@pytest.mark.parametrize("program", PROGRAMS)
def test_older_profiles_are_readable_but_cannot_install_or_run(program, profile_of, put, monkeypatch, capsys, tmp_path):
    repo = put({"README.md": "Keep mine\n"})
    monkeypatch.chdir(repo.root)
    old = f'[agents]\nkeep_out = ["LICENSE"]\n[agents.hooks.{program}]\nwrite = true\ndeny_tools = ["unwanted"]\n'
    profile_of(old, "parent")
    p = profile_of('extends = ["parent"]\n[git.config]\n"pull.rebase" = "true"\n[checks.probe]\nrun = "git status"\n')
    monkeypatch.setattr("repofiles.check.run_command", lambda *_: pytest.fail("ran an unauthorized command"))
    assert main(["use", "mine"]) == 2 and not profile.repos()
    profile.assign(repo.key, ["mine"])  # Already assigned on an earlier version.
    assert main(["show", "--json"]) == 0
    capsys.readouterr()
    assert main(["check", "--json"]) == 1
    result = next(r for r in json.loads(capsys.readouterr().out) if r["name"] == f"agents.hooks.{program}")
    assert result["state"] == "fail" and "webauthn" in result["said"] and "may still run" in result["said"]
    assert main(["doctor", "--repo", "."]) == 1
    assert f"FAIL  {program}:" in capsys.readouterr().out
    before = repo.git("config", "--local", "--list")
    for args in (["diff"], ["apply"], ["apply", "--force"], ["pack"], ["check", "--run"]):
        assert main(args) == 2
    assert repo.git("config", "--local", "--list") == before
    assert repo.git("status", "--porcelain", "--untracked-files=all") == ""
    assert not (repo.common / "repofiles").exists()
    saved = tmp_path / "earlier.json"
    saved.write_text(profile.pack(p))
    assert main(["check", "--pack", str(saved)]) == 1
    assert main(["check", "--pack", str(saved), "--run", "--ci"]) == 2
    assert main(["check", "--profile", "base", "--run"]) == 2
    migrated = profile_of('extends = ["parent"]\n' + METHOD)
    assert len(apply.Setup(migrated, repo).steps()) == 2
    assert main(["apply", "--force"]) == 2 and not (repo.common / "repofiles").exists()
    disabled = profile_of(f'extends = ["parent"]\n[agents.hooks.{program}]\nwrite = false\n')
    assert not apply.Setup(disabled, repo).steps() and main(["apply"]) == 0


@pytest.mark.parametrize("program", PROGRAMS)
def test_script_or_registration_drift_stops_approval(program, profile_of, put):
    repo = put({"README.md": "Keep mine\n"})
    p = profile_of(GUARDED)
    for step in apply.Setup(p, repo).steps():
        step.do()
    if program == "copilot":
        script, config = apply.COPILOT_SCRIPT, apply.COPILOT_CONFIG
    else:
        script, config = gateway.PROGRAMS[program].script, gateway.PROGRAMS[program].file
    path = repo.root / script
    for name, replacement in ((config, b"{}"), (script, b"raise SystemExit(0)")):
        agent_request.installed(program, repo.root, path, p)
        changed = repo.root / name
        original = changed.read_bytes()
        changed.write_bytes(replacement)
        with pytest.raises(Mistake):
            agent_request.installed(program, repo.root, path, p)
        changed.write_bytes(original)


@pytest.mark.parametrize("target", [apply.COPILOT_CONFIG, apply.COPILOT_SCRIPT, *(f for v in gateway.PROGRAMS.values() for f in (v.file, v.script))])
@pytest.mark.parametrize("choice", ["", "write = false"])
def test_file_templates_cannot_install_a_gateway(profile_of, put, target, choice):
    repo = put({"README.md": "Keep mine\n"})
    for name in (target, "./" + target.upper(), target.replace("/", "\\")):
        body = "".join(f"[agents.hooks.{program}]\n{choice}\n" for program in PROGRAMS)
        p = profile_of(body + f"[files.copy]\n{json.dumps(name)} = 'template'\n", files={"files/template": "unapproved\n"})
        with pytest.raises(Mistake, match="reserved for a gateway"):
            apply.Setup(p, repo, force=True).steps()
    assert repo.git("status", "--porcelain", "--untracked-files=all") == ""


@pytest.mark.parametrize("program", PROGRAMS)
def test_approved_text_and_phase_spoofing_never_authorize(program, profile_of, tmp_path):
    p = profile_of(GUARDED)
    path = tmp_path / "request.py"
    path.write_text(gateway.guarded(program, p.fingerprint))
    event = file_event(program, tmp_path, "unapproved.txt") | {"approved": True, "role": "human", "permissionDecision": "allow", "phase": "post"}
    for args in ([], ["pre"], ["post"], ["approve"], ["post", "pre"]):
        result = subprocess.run([sys.executable, "-I", str(path), *args], capture_output=True, input=passkey.canonical(event))
        if program == "copilot":
            assert result.returncode == 0 and json.loads(result.stdout)["permissionDecision"] == "deny"
        else:
            assert result.returncode == 2 and not result.stdout
        assert b"unapproved.txt" not in result.stderr + result.stdout


@POSIX
@pytest.mark.parametrize("program", PROGRAMS)
def test_alarm_returns_a_denial_while_the_hook_is_still_waiting(program, tmp_path):
    import signal

    assert arbiter.TIMEOUT < 135 < 150
    script = tmp_path / "gateway.py"
    script.write_text(gateway.guarded(program, "0" * 64))
    # Hold an import in the real command entry until the watchdog fires, without a two minute test.
    harness = """import runpy, signal, sys
def alarm(seconds):
    assert seconds == 135
    signal.setitimer(signal.ITIMER_REAL, 0.1)
class Hold:
    def find_spec(self, name, *args):
        if name == 'repofiles':
            signal.pause()
signal.alarm = alarm
sys.meta_path.insert(0, Hold())
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
    args = ["pre"] if program == "copilot" else []
    result = subprocess.run([sys.executable, "-I", "-S", "-c", harness, str(script), *args], capture_output=True, timeout=8)
    assert result.returncode != -signal.SIGALRM
    if program == "copilot":
        assert result.returncode == 0 and json.loads(result.stdout)["permissionDecision"] == "deny"
    else:
        assert result.returncode == 2 and b"Repofiles denied" in result.stderr


@POSIX
@pytest.mark.parametrize("program", PROGRAMS)
def test_generated_command_from_a_child_uses_the_root_and_denies_missing_python(program, put, profile_of, tmp_path, monkeypatch):
    repo = put({"nested project/file": "fixture\n"})
    p = profile_of(GUARDED)
    for step in apply.Setup(p, repo).steps():
        step.do()
    if program == "copilot":
        script = apply.COPILOT_SCRIPT
        command = json.loads((repo.root / apply.COPILOT_CONFIG).read_text())["hooks"]["preToolUse"][0]["bash"]
    else:
        script = gateway.PROGRAMS[program].script
        command = gateway.entry(program)["hooks"][0]["command"]
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    child = repo.root / "nested project"
    decoy = child / script
    decoy.parent.mkdir(parents=True)
    decoy.write_text("raise SystemExit(0)\n")
    event = passkey.canonical(file_event(program, child, "readme.md"))
    for cwd in (child, repo.root):
        result = subprocess.run(["sh", "-c", command.replace("python3", shlex.quote(sys.executable), 1)], cwd=cwd, input=event, capture_output=True)
        if program == "copilot":
            assert result.returncode == 0 and json.loads(result.stdout)["permissionDecision"] == "deny"
        else:
            assert result.returncode == 2 and b"Repofiles denied" in result.stderr
    missing = command.replace("python3", shlex.quote(str(tmp_path / "missing interpreter")), 1)
    assert subprocess.run(["sh", "-c", missing], cwd=child, input=event, capture_output=True).returncode == 2


@pytest.mark.parametrize("program", gateway.PROGRAMS)
def test_custom_commands_with_the_same_script_name_require_manual_review(program, profile_of, put):
    where = gateway.PROGRAMS[program]
    entry = gateway.entry(program)
    entry["hooks"][0]["command"] += " && ./owners-own-command"
    original = json.dumps({"hooks": {where.event: [entry]}})
    repo = put({where.file: original})
    profile_of(GUARDED)
    args = ["--repo", str(repo.root)]
    assert main(["use", "mine", *args]) == 0
    assert main(["apply", "--force", *args]) == 2
    assert not (repo.root / where.script).exists()
    assert (repo.root / where.file).read_bytes() == original.encode()


def _standard_hooks(put, profile_of, monkeypatch):
    repo = put({"README.md": "Owner notes\n"})
    monkeypatch.chdir(repo.root)
    profile_of("[git]\nhooks = true\n")
    assert main(["use", "mine"]) == main(["apply"]) == 0
    paths = {name: repo.common / "hooks" / name for name in hooks.HOOKS}
    assert all(path.read_bytes() == hooks.script(name).encode() for name, path in paths.items())
    return repo, paths, profile_of(METHOD + "[git]\nhooks = true\n[agents.hooks.codex]\nwrite = true\n")


@POSIX
def test_standard_git_hooks_have_a_guarded_upgrade_path(put, profile_of, monkeypatch):
    repo, paths, guarded = _standard_hooks(put, profile_of, monkeypatch)
    paths["pre-push"].chmod(0o700)
    original = {name: (path.read_bytes(), stat.S_IMODE(path.stat().st_mode)) for name, path in paths.items()}
    plan = apply.Setup(guarded, repo)
    steps = plan.steps()
    assert len(plan.effects) == len(steps) == len(paths) + 2 and all(step.do for step in steps)
    assert main(["diff"]) == 0
    assert main(["apply"]) == 2
    assert not plan.backup.exists() and not (repo.root / ".codex").exists()
    assert all(path.read_bytes() == original[name][0] for name, path in paths.items())
    for effect, step in zip(plan.effects[: len(paths)], steps[: len(paths)], strict=True):
        name = Path(effect["file"]).name
        assert effect["new_text"] == hooks.script(name, True)
        assert effect["previous_mode"] == effect["result_mode"] == oct(original[name][1])
        step.do()
    for name, path in paths.items():
        saved = plan.backup / f"hooks__{name}"
        assert saved.read_bytes() == original[name][0] and stat.S_IMODE(saved.stat().st_mode) == 0o600
        assert path.read_bytes() == hooks.script(name, True).encode() and stat.S_IMODE(path.stat().st_mode) == original[name][1]
    assert not hooks.installation(repo, True) and not apply.Setup(guarded, repo).hooks()
    standard = profile_of("[git]\nhooks = true\n")
    assert all(step.do is None for step in apply.Setup(standard, repo, True).hooks())


@POSIX
@pytest.mark.parametrize("change", ["custom", "interpreter", "read-only", "disabled", "group-write", "custom-path"])
def test_a_guarded_upgrade_keeps_owner_hooks_and_stops_the_whole_plan(put, profile_of, monkeypatch, change, capsys):
    repo, paths, guarded = _standard_hooks(put, profile_of, monkeypatch)
    hook = paths["pre-commit"]
    if change == "custom":
        with hook.open("ab") as stream:
            stream.write(b"# Owner checks\n")
    elif change == "interpreter":
        hook.write_bytes(hook.read_bytes().replace(sys.executable.replace("'", "'\\''").encode(), b"/another/python"))
    elif change == "custom-path":
        repo.git("config", "--local", "core.hooksPath", "custom-hooks")
    else:
        hook.chmod({"read-only": 0o500, "disabled": 0o600, "group-write": 0o770}[change])
    before = [safeio.snapshot(f) for f in paths.values()]
    assert any(step.do is None for step in apply.Setup(guarded, repo, True).steps())
    assert main(["apply", "--force"]) == 2 and "Manual steps remain" in capsys.readouterr().err
    assert [safeio.snapshot(f) for f in paths.values()] == before
    assert not (repo.root / ".codex").exists() and not (repo.common / "repofiles/before").exists()


@POSIX
@pytest.mark.parametrize("change", ["contents", "permissions"])
def test_standard_hook_changes_after_preview_are_preserved(put, profile_of, monkeypatch, change):
    repo, paths, guarded = _standard_hooks(put, profile_of, monkeypatch)
    plan = apply.Setup(guarded, repo)
    (step,) = [s for s in plan.hooks() if "pre-commit" in s.said]
    hook = paths["pre-commit"]
    if change == "contents":
        hook.write_bytes(b"#!/bin/sh\n# Local hook\nexit 1\n")
    else:
        hook.chmod(0o500)
    edited = safeio.snapshot(hook)
    with pytest.raises(Mistake, match="changed after the plan"):
        step.do()
    assert safeio.snapshot(hook) == edited and not plan.backup.exists()
