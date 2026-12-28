"""The ordinary suite never touches a real credential or a network service."""

import json
import os
import secrets
import socket
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest

from repofiles import agent_request, apply, arbiter, gateway, github, hooks, passkey, profile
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
        entry = gateway.entry(program, True)["hooks"][0]
        assert entry["timeout"] == (150000 if program == "gemini" else 150)
        old = gateway.by_hand(program)
        new = gateway.registered(old, program, True)
        assert new != old and gateway.registered(new, program, True) == new
    assert text == gateway.guarded(program, p.fingerprint)
    assert p.fingerprint in text and "repofiles.agent_request" in text


@pytest.mark.parametrize("program", PROGRAMS)
def test_unavailable_helper_returns_client_specific_denial(tmp_path, program, profile_of):
    p = profile_of(GUARDED)
    path = tmp_path / "copy.py"
    path.write_text(gateway.guarded(program, p.fingerprint))
    result = subprocess.run([sys.executable, "-I", "-S", str(path), "pre"], capture_output=True, input=b'{"approved":true}')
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
