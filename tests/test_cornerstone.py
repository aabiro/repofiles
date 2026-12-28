"""What happens with a fresh home, an existing repo, or a gateway left installed."""

import json
import os
import stat
import sys
import tomllib
from pathlib import Path

import pytest
from conftest import git

from repofiles import gateway, profile
from repofiles.apply import COPILOT_CONFIG, COPILOT_SCRIPT, Setup
from repofiles.check import check
from repofiles.cli import main
from repofiles.schema import PROGRAMS, Mistake


def state(path):
    return path.read_bytes(), stat.S_IMODE(path.stat().st_mode), path.stat().st_mtime_ns


def apply_steps(p, repo):
    for step in Setup(p, repo).steps():
        if step.do:
            step.do()


def test_first_run_is_blank_and_private(put, capsys):
    repo = put({"README.md": "# Project\n"})
    root = profile.home()
    assert main(["init"]) == 0
    mine = root / "profiles/mine"
    page = mine / "agents/project.md"
    settings = mine / "profile.toml"
    assert not page.read_bytes()
    text = settings.read_text()
    assert text.startswith("# The top-level name arbiter is reserved")
    assert "arbiter" not in tomllib.loads(text)
    assert "# [agents.hooks.codex]\n# write = true" in text and text.count("[agents.hooks.") == 1
    assert not ({"hooks", "claude"} & tomllib.loads(text)["agents"].keys())
    p = profile.load(["mine"])
    assert p.folders == [mine]
    assert p.get("agents.write") is False and not p.get("agents.keep_out")
    assert not p.get("git.config") and not p.get("git.hooks") and not p.get("agents.hooks")
    assert not Setup(p, repo).steps()
    args = ["--repo", str(repo.root)]
    assert main(["use", "mine", *args]) == 0
    assert main(["check", *args]) == 0 and "Only the built-in merge conflict check ran" in capsys.readouterr().out
    assert main(["apply", *args]) == 0
    assert git(repo.root, "status", "--porcelain").stdout == ""
    if os.name != "nt":
        assert stat.S_IMODE(root.stat().st_mode) == 0o700
        assert all(stat.S_IMODE(f.stat().st_mode) == 0o600 for f in [page, settings, root / "repos.json"])
    page.write_text("## Project\n\nRun the project tests.\n")
    settings.write_text(text.replace("write = false", "write = true"))
    assert main(["apply", *args]) == 0
    agents = (repo.root / "AGENTS.md").read_text()
    assert "Run the project tests." in agents and "arbiter" not in agents and "## Safety" not in agents
    assert not (repo.root / "CLAUDE.md").exists()
    assert main(["init"]) == 2 and page.read_text().startswith("## Project")


def test_examples_are_a_choice():
    assert main(["init", "--example"]) == 0
    p = profile.load(["mine"])
    assert p.get("git.hooks") and p.get("agents.write") and p.get("agents.rules") == ["working", "safety", "finishing"]


@pytest.mark.parametrize("value", ["[]", '["watch"]', "{}", "false", "42", "{ graph = [] }"])
def test_no_list_or_graph_contract_is_implied(profile_of, value):
    with pytest.raises(Mistake, match="arbiter is reserved"):
        profile_of(f"arbiter = {value}")


def test_reserved_in_a_pack_is_rejected_before_checking(put, tmp_path, capsys):
    repo = put({"README.md": "# Project\n"})
    data = json.loads(profile.pack(profile.load(["base"])))
    data["settings"]["arbiter"] = None
    path = tmp_path / "input.json"
    path.write_text(json.dumps(data))
    assert main(["check", "--pack", str(path), "--repo", str(repo.root)]) == 2
    assert "arbiter is reserved" in capsys.readouterr().err


def test_other_settings_are_not_an_installation_target(tmp_path, folder, monkeypatch):
    root = profile.home()
    root.mkdir()
    original = root / "AGENTS.md"
    original.write_text("## Project\n")
    before = state(original)
    for args in (["init"], ["use", "base", "--repo", str(folder)], ["lock"], ["unlock"], ["trust", "base"], ["get", str(folder)]):
        assert main(args) == 2
        assert list(root.iterdir()) == [original] and state(original) == before
    monkeypatch.setenv("REPOFILES_HOME", str(root / "other"))
    assert main(["init"]) == 2
    other = root.with_name(".repofiles-cli")
    monkeypatch.setenv("REPOFILES_HOME", str(other))
    assert main(["init"]) == 0 and (other / "profiles/mine/profile.toml").is_file()
    assert state(original) == before and list(root.iterdir()) == [original]


@pytest.mark.parametrize("present", [False, True])
def test_doctor_touches_nothing(present):
    assert main(["init"]) == 0
    root = profile.home()
    probe = root / ".probe"
    if present:
        probe.write_bytes(Path(__file__).read_bytes())
    before = (root.stat().st_mtime_ns, state(probe) if present else None)
    assert main(["doctor"]) == 0
    assert probe.exists() is present
    assert (root.stat().st_mtime_ns, state(probe) if present else None) == before


@pytest.mark.skipif(os.name == "nt", reason="Windows has no repofiles lock")
def test_actual_lock_and_unlock(put, capsys):
    repo = put({"README.md": "# Project\n"})
    assert main(["init"]) == 0
    args = ["--repo", str(repo.root)]
    assert main(["use", "mine", *args]) == 0
    book = profile.home() / "repos.json"
    before = book.read_bytes()
    try:
        assert main(["lock"]) == 0
        assert main(["doctor"]) == 0 and "locked or read-only" in capsys.readouterr().out
        assert main(["use", "team", *args]) == 2 and book.read_bytes() == before
        if sys.platform == "darwin":
            assert book.stat().st_flags & stat.UF_IMMUTABLE
        else:
            assert not book.stat().st_mode & 0o222
    finally:
        assert main(["unlock"]) == 0
    assert main(["use", "team", *args]) == 0 and book.read_bytes() != before


@pytest.mark.parametrize("program", PROGRAMS)
@pytest.mark.parametrize("table", ["", "incomplete"])
def test_omission_cannot_hide_a_gateway(program, table, put, profile_of, capsys):
    repo = put({"README.md": "# Project\n"})
    key = f"agents.hooks.{program}"
    p = profile_of(f'arbiter = {{ method = "webauthn" }}\n[agents]\nkeep_out = ["LICENSE"]\n[{key}]\nwrite = true')
    apply_steps(p, repo)
    repo.git("add", "-A")
    chosen = [r for r in check(p, repo) if r.name == key]
    assert len(chosen) == 1 and chosen[0].state == "ok"
    names = (COPILOT_CONFIG, COPILOT_SCRIPT) if program == "copilot" else (gateway.PROGRAMS[program].file, gateway.PROGRAMS[program].script)
    before = [state(repo.root / n) for n in names]
    body = f'[{key}]\ndeny_tools = ["bash"]' if table else ""
    quiet = profile_of(body)
    args = ["--repo", str(repo.root)]
    assert main(["use", "mine", *args]) == 0
    for cmd in ("diff", "apply"):
        assert main([cmd, *args]) == 0
        text = capsys.readouterr().out
        assert "may still run" in text and "Needs manual review" in text and "Nothing to change" not in text
    assert main(["check", *args]) == 1
    assert main(["doctor", *args]) == 1
    assert [r.name for r in check(quiet, repo) if r.state == "fail"] == [key]
    assert [state(repo.root / n) for n in names] == before


def test_root_and_child_have_different_launch_checks(put, profile_of, monkeypatch, capsys):
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    repo = put({"src/helpers/file.txt": "a\n"})
    p = profile_of('arbiter = { method = "webauthn" }\n[agents]\nkeep_out = ["*.lock"]\n[agents.hooks.claude]\nwrite = true')
    profile.assign(repo.key, ["mine"])
    child = repo.root / "src/helpers"
    monkeypatch.chdir(child)
    assert main(["apply"]) == 2  # Missing enrollment stops installation at the root too.
    assert not (repo.root / ".claude").exists()
    apply_steps(p, repo)  # Exercise the planned file layout in the disposable repo.
    repo.git("add", "-A")
    assert (repo.root / gateway.PROGRAMS["claude"].file).exists() and not (child / ".claude").exists()
    assert main(["doctor", "--repo", "."]) == 1
    text = capsys.readouterr().out
    assert str(repo.root) in text and "child session" in text
    assert main(["doctor", "--repo", str(repo.root)]) == 1  # No real passkey in a test.
    text = capsys.readouterr().out
    assert "child session" not in text and "claude: gateway files match" in text and "FAIL" in text
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(child))
    assert main(["doctor", "--repo", str(repo.root)]) == 1
    assert "child session" in capsys.readouterr().out
    assert not Setup(p, repo).steps()


def test_bad_profile_stops_a_real_commit(put, profile_of):
    repo = put({"README.md": "# Project\n"})
    p = profile_of("[git]\nhooks = true\n")
    profile.assign(repo.key, ["mine"])
    apply_steps(p, repo)
    args = ["doctor", "--repo", str(repo.root)]
    assert main(args) == 0
    (p.folders[0] / "profile.toml").write_text("[arbiter]\n")
    assert main(args) == 2
    result = git(repo.root, "commit", "--allow-empty", "-m", "test", ok=False)
    assert result.returncode != 0 and "arbiter is reserved" in result.stderr


def test_git_hook_path_and_manual_changes_are_reported(put, profile_of):
    repo = put({"README.md": "# Project\n"})
    p = profile_of("[git]\nhooks = true\n")
    profile.assign(repo.key, ["mine"])
    apply_steps(p, repo)
    hook = repo.common / "hooks/pre-commit"
    hook.write_text(hook.read_text() + "# mine\n")
    before = state(hook)
    apply_steps(p, repo)
    assert state(hook) == before
    args = ["doctor", "--repo", str(repo.root)]
    assert main(args) == 1
    repo.git("config", "core.hooksPath", ".hooks")
    assert main(args) == 1
    assert not (repo.root / ".hooks").exists()


def test_record_must_match_the_actual_checks(put, tmp_path, capsys):
    repo = put({"a": "a\n"})
    args = ["--repo", str(repo.root)]
    assert main(["use", "strict", *args]) == 0
    out = tmp_path / "report.json"
    assert main(["check", *args, "--record", str(out)]) == 1
    record = json.loads(out.read_bytes())
    assert not record["passed"] and "fail" in record["results"].values()
    verify = ["verify", str(out), *args]
    assert main(verify) == 1 and "Signature not checked" in capsys.readouterr().out
    assert main([*verify, "--who", "robin"]) == 2
    assert main([*verify, "--signers", str(out)]) == 2
    out.write_text(json.dumps(record | {"passed": True}))
    assert main(verify) == 2 and "contradicts" in capsys.readouterr().err
    assert main(["sign", str(out), "--key", str(tmp_path / "unused")]) == 2
    assert not (tmp_path / "report.json.sig").exists()
    for bad in ({"passed": "false"}, {"results": {}}, {"results": {"files.conflicts": "maybe"}}, {"commit": "HEAD"}, {"repofiles_record": True}):
        out.write_text(json.dumps(record | bad))
        assert main(verify) == 2
    out.write_text('{"passed": true, ' + json.dumps(record)[1:])
    assert main(verify) == 2
