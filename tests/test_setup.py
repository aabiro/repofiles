"""Apply, the hooks and the command line, against real Git."""

import json
import os
import shutil
import subprocess
import sys

import pytest
from conftest import git

from repofiles import profile
from repofiles.apply import END, START, Setup
from repofiles.cli import main
from repofiles.repo import Repo
from repofiles.schema import Mistake


def do(p, repo, **k):
    steps = Setup(p, repo, **k).steps()
    for s in steps:
        if s.do:
            s.do()
    return [s.said for s in steps]


def test_apply_twice_changes_nothing_the_second_time(put, folder):
    repo = put({"README.md": "# x\n"})
    p = profile.load(["team", "python"])
    assert do(p, repo)
    assert do(p, repo) == []
    assert (folder / "AGENTS.md").is_file()
    assert not (folder / "CLAUDE.md").exists()
    assert "{{repofiles" not in (folder / ".github/workflows/ci.yml").read_text() and "branches: [main]" in (folder / ".github/workflows/ci.yml").read_text()


def test_the_starters_pass_their_own_checks(put, folder):
    """What apply writes must satisfy check."""
    from repofiles.check import check

    repo = put(
        {
            "README.md": "# x\n## Install\n## License\n",
            ".gitignore": ".env\n.venv/\n__pycache__/\n",
            "LICENSE": "x\n",
            "CODE_OF_CONDUCT.md": "x\n",
            "pyproject.toml": "[project]\n",
            ".github/CODEOWNERS": "* @me\n",
        }
    )
    p = profile.load(["open-source", "team", "python"])
    do(p, repo)
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "chore: set up the repo", "--no-verify")
    assert [r for r in check(p, repo) if r.state == "fail" and r.name != "commits"] == []


@pytest.mark.parametrize("name", ["agents", "solo", "team", "open-source"])
@pytest.mark.parametrize("existing", [False, True])
def test_client_files_are_opt_in(name, existing, put, folder):
    files = {"README.md": "# Project\n"}
    previous = b"@AGENTS.md\r\n\r\nMy existing instructions.\r\n"
    if existing:
        files["CLAUDE.md"] = previous
    repo = put(files)
    p = profile.load([name])
    assert p.get("agents.write") is True and not p.get("agents.claude")
    assert not p.get("agents.hooks") and not p.get("arbiter")
    for force in (False, True):
        do(p, repo, force=force)
        assert (folder / "AGENTS.md").is_file()
        path = folder / "CLAUDE.md"
        assert (path.read_bytes() if path.exists() else None) == (previous if existing else None)
        assert not any((folder / item).exists() for item in (".claude", ".codex", ".gemini", ".github/hooks"))


def test_starter_leaves_a_personal_claude_page_untouched(put, folder):
    text = b"These are my instructions.\r\n"
    repo = put({"CLAUDE.md": text})
    do(profile.load(["agents"]), repo)
    assert (folder / "CLAUDE.md").read_bytes() == text


def test_pointer_can_still_be_requested_without_a_hook(put, folder, profile_of):
    p = profile_of('extends = ["team"]\n[agents]\nclaude = true\n')
    repo = put({"README.md": "# Project\n"})
    do(p, repo)
    assert do(p, repo) == []
    assert (folder / "CLAUDE.md").read_bytes() == b"@AGENTS.md\n"
    assert not (folder / ".claude").exists()


def test_your_files_are_yours(put, folder, profile_of):
    repo = put({".editorconfig": "mine\n", "AGENTS.md": "# Ours\n\nKeep this.\n", "CLAUDE.md": "Be kind.\n"})
    p = profile_of('extends = ["base", "agents"]\n[agents]\nclaude = true\n')
    said = do(p, repo)
    assert any("Left .editorconfig alone" in s for s in said) and (folder / ".editorconfig").read_text() == "mine\n"
    text = (folder / "AGENTS.md").read_text()
    assert text.startswith("# Ours\n\nKeep this.\n") and START in text and END in text
    assert (folder / "CLAUDE.md").read_text() == "@AGENTS.md\n\nBe kind.\n"
    do(p, repo, force=True)
    assert "root = true" in (folder / ".editorconfig").read_text()
    assert [f.read_text() for f in (folder / ".git/repofiles/before").rglob(".editorconfig")] == ["mine\n"]


def test_a_file_it_wrote_is_updated_until_you_change_it(put, folder, profile_of):
    repo = put({"a": "a\n"})
    text = '[files.copy]\n"x.txt" = "x"'
    do(profile_of(text, files={"files/x": "one\n"}), repo)
    assert do(profile_of(text, files={"files/x": "two\n"}), repo) == ["Update x.txt"]
    (folder / "x.txt").write_text("mine\n")
    assert "yours" in do(profile_of(text, files={"files/x": "three\n"}), repo)[0]


@pytest.mark.parametrize("where", ["../out", "/tmp/out", ".git/hooks/pre-commit", "a/../../out", "link/out"])
def test_a_profile_cannot_write_outside_the_repo(put, folder, tmp_path, profile_of, where):
    repo = put({"a": "a\n"})
    (folder / "link").symlink_to(tmp_path)
    with pytest.raises(Mistake, match="safe place"):
        Setup(profile_of(f'[files.copy]\n"{where}" = "x"', files={"files/x": "x"}), repo).steps()


@pytest.mark.parametrize(
    "key", ["core.fsmonitor", "alias.st", "core.sshCommand", "credential.helper", "filter.x.clean", "include.path", "core.hooksPath", "diff.x.textconv", "user.email", "gpg.program", "nodots"]
)
def test_a_profile_cannot_plant_a_program_in_git_settings(put, profile_of, key):
    with pytest.raises(Mistake):
        Setup(profile_of(f'[git.config]\n"{key}" = "x"'), put({"a": "a\n"})).steps()


def test_a_profile_cannot_read_files_outside_itself(put, tmp_path, profile_of):
    (tmp_path / "private").write_text("x")
    with pytest.raises(Mistake, match="no files/"):
        Setup(profile_of('[files.copy]\n"a.txt" = "../../../../../private"'), put({"a": "a\n"})).steps()


def test_other_hooks_are_kept(put, folder):
    repo = put({"a": "a\n"})
    (folder / ".git/hooks/pre-commit").write_text("#!/bin/sh\necho mine\n")
    said = do(profile.load(["base"]), repo)
    assert any("Left your pre-commit hook alone" in s for s in said) and "mine" in (folder / ".git/hooks/pre-commit").read_text()
    git(folder, "config", "core.hooksPath", ".husky")
    assert any(".husky" in s for s in do(profile.load(["base"]), repo))


@pytest.fixture
def live(put, folder, tmp_path):
    """A repo with its hooks on, and somewhere to push."""
    put({"README.md": "# x\n", ".gitignore": ".env\n"}, "chore: start")
    git(tmp_path, "init", "-q", "--bare", "far.git")
    git(folder, "remote", "add", "origin", str(tmp_path / "far.git"))
    assert main(["use", "team", "--repo", str(folder)]) == 0
    assert main(["apply", "--repo", str(folder)]) == 0
    r = git(folder, "push", "-q", "-u", "origin", "main", ok=False)
    assert r.returncode == 0, r.stderr  # the first push has to be allowed
    return folder


def test_commit_hooks(live):
    (live / "a.txt").write_text("a\n")
    git(live, "add", "a.txt")
    r = git(live, "commit", "-m", "did stuff", ok=False)
    assert r.returncode and "Start with a type" in r.stderr
    git(live, "commit", "-m", "feat: add a")
    (live / "k.txt").write_text("AKIA" + "ABCDEFGHIJKLMNOP\n")
    git(live, "add", "k.txt")
    (live / "k.txt").write_text("clean now\n")  # what is staged counts, not what is on disk
    r = git(live, "commit", "-m", "feat: add k", ok=False)
    assert r.returncode and "k.txt:1 looks like an AWS key" in r.stderr


def test_push_hooks(live):
    (live / "a.txt").write_text("a\n")
    git(live, "add", "a.txt")
    git(live, "commit", "-m", "feat: add a")
    r = git(live, "push", "origin", "main", ok=False)
    assert r.returncode and "main is protected" in r.stderr
    r = git(live, "push", "origin", "main:Bad_Name", ok=False)
    assert r.returncode and "doesn't look like" in r.stderr
    git(live, "push", "-q", "origin", "main:feat/a")
    r = git(live, "push", "origin", ":main", ok=False)
    assert r.returncode and "can't be deleted" in r.stderr
    git(live, "commit", "-q", "--amend", "--no-verify", "-m", "sloppy")
    r = git(live, "push", "origin", "main:feat/b", ok=False)
    assert r.returncode and "Start with a type" in r.stderr


def test_rewriting_main_is_stopped_even_when_direct_pushes_are_fine(live):
    assert main(["use", "base", "--repo", str(live)]) == 0
    (live / "a.txt").write_text("a\n")
    git(live, "add", "a.txt")
    git(live, "commit", "-qm", "add a")
    git(live, "push", "-q", "origin", "main")
    git(live, "commit", "-q", "--amend", "-m", "add a again")
    r = git(live, "push", "--force", "origin", "main", ok=False)
    assert r.returncode and "would rewrite main" in r.stderr


def test_a_repo_with_no_profile_is_not_held_up(live):
    os.remove(profile.home() / "repos.json")
    git(live, "commit", "-q", "--allow-empty", "-m", "anything")


def test_borrowed_commands_wait_for_a_yes(put, folder, profile_of, capsys):
    put({"a": "a\n"})
    profile_of('[checks.x]\nrun = "touch ran"', "sam/profiles/web", root="from")
    main(["use", "sam/web", "--repo", str(folder)])
    assert main(["check", "--run", "--repo", str(folder)]) == 2 and main(["apply", "--repo", str(folder)]) == 2
    assert "came from somebody else" in capsys.readouterr().err and not (folder / "ran").exists()
    assert main(["trust", "sam/web"]) == 0 and "touch ran" in capsys.readouterr().out
    main(["check", "--run", "--repo", str(folder)])
    assert (folder / "ran").exists()


def test_get_and_match(tmp_path, folder, put, capsys):
    put({"a": "a\n"})
    theirs = tmp_path / "sam"
    (theirs / "profiles/web").mkdir(parents=True)
    (theirs / "profiles/web/profile.toml").write_text('about = "Sam\'s"\n')
    git(theirs, "init", "-q")
    git(theirs, "add", "-A")
    git(theirs, "commit", "-qm", "x")
    assert main(["init"]) == 0 and main(["init"]) == 2
    assert main(["get", str(theirs)]) == 0 and "sam/web" in capsys.readouterr().out
    assert main(["get", str(theirs)]) == 0
    git(folder, "remote", "add", "origin", "https://github.com/me/site.git")
    assert main(["use", "mine", "--match", "github.com/me/*"]) == 0
    assert Repo(folder).names() == ["mine"]
    assert main(["use", "sam/web", "--repo", str(folder)]) == 0 and Repo(folder).names() == ["sam/web"]


def test_records(put, folder, tmp_path, capsys):
    repo = put({"README.md": "# x\n", ".gitignore": ".env\n"})
    main(["use", "base", "--repo", str(folder)])
    out = tmp_path / "r.json"
    main(["check", "--repo", str(folder), "--record", str(out)])
    d = json.loads(out.read_text())
    assert d["commit"] == repo.head and d["rules"] == profile.load(["base"]).fingerprint and d["passed"] is False
    assert "robin" not in out.read_text().lower()
    capsys.readouterr()
    assert main(["verify", str(out), "--repo", str(folder), "--profile", "base"]) == 1  # it didn't pass
    assert capsys.readouterr().out.count("ok  ") == 2
    main(["verify", str(out), "--repo", str(folder), "--profile", "ci"])
    assert "The rules differ" in capsys.readouterr().out
    (folder / "README.md").write_text("changed\n")
    assert main(["check", "--repo", str(folder), "--record", str(out)]) == 2


@pytest.mark.skipif(not shutil.which("ssh-keygen"), reason="no ssh-keygen")
def test_signed_records(put, folder, tmp_path):
    put({"a": "a\n"}, "chore: start")
    assert main(["use", "conventional", "--repo", str(folder)]) == 0
    out, key = tmp_path / "r.json", tmp_path / "key"
    assert main(["check", "--repo", str(folder), "--record", str(out)]) == 0
    d = json.loads(out.read_text())
    assert d["passed"] is True and "fail" not in d["results"].values()
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    assert main(["sign", str(out), "--key", str(key)]) == 0
    signers = tmp_path / "signers"
    signers.write_text("robin " + key.with_suffix(".pub").read_text())
    ask = ["verify", str(out), "--repo", str(folder), "--signers", str(signers), "--who"]
    assert main([*ask, "robin"]) == 0 and main([*ask, "sam"]) == 1
    out.write_text(json.dumps(d | {"rules": "0" * 64}))
    assert main([*ask, "robin"]) == 1


def test_pack_check_and_lock(put, folder, capsys):
    put({"README.md": "# x\n"})
    main(["init"])
    main(["use", "base", "--repo", str(folder)])
    assert main(["pack", "--repo", str(folder)]) == 0
    assert main(["check", "--repo", str(folder), "--pack", str(folder / ".github/repofiles.json"), "--json"]) == 1
    if sys.platform == "win32":
        capsys.readouterr()
        assert main(["lock"]) == 2 and "Windows" in capsys.readouterr().err and main(["unlock"]) == 2
    else:
        assert main(["lock"]) == 0
        if sys.platform != "darwin" and os.geteuid():
            assert main(["use", "ci", "--repo", str(folder)]) == 2
        assert main(["unlock"]) == 0
    assert main(["use", "ci", "--repo", str(folder)]) == 0
    assert main(["check", "--all"]) in (0, 1) and main(["show", "--repo", str(folder)]) == 0 and main(["agents", "--repo", str(folder)]) == 0
    assert main(["diff", "--repo", str(folder)]) == 0


def test_from_another_folder(tmp_path, capsys):
    (tmp_path / "empty").mkdir()
    assert main(["check", "--repo", str(tmp_path / "empty")]) == 2 and "not in a Git repo" in capsys.readouterr().err
