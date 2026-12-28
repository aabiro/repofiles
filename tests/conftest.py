import subprocess
from pathlib import Path

import pytest

from repofiles.repo import Repo


def git(folder, *args, ok=True):
    r = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True)
    assert not ok or r.returncode == 0, r.stderr
    return r


@pytest.fixture(autouse=True)
def alone(tmp_path, monkeypatch):
    """Nobody's real settings are read or changed."""
    for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    assert Path.home() == tmp_path / "home"
    monkeypatch.setenv("REPOFILES_HOME", str(tmp_path / "home" / ".repofiles"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "home" / ".gitconfig"))
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / ".gitconfig").write_text("[user]\nname = Robin Vale\nemail = robin@example.com\n[init]\ndefaultBranch = main\n[commit]\ngpgsign = false\n")


@pytest.fixture
def folder(tmp_path):
    f = tmp_path / "work"
    f.mkdir()
    git(f, "init", "-q")
    return f


@pytest.fixture
def put(folder):
    def do(files, message="Start"):
        for name, text in files.items():
            p = folder / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(text) if isinstance(text, bytes) else p.write_text(text, newline="\n")
        git(folder, "add", "-Af")
        if message:
            git(folder, "commit", "-qm", message)
        return Repo(folder)

    return do


@pytest.fixture
def profile_of(tmp_path):
    """Write a profile and load it."""
    from repofiles import profile

    def do(text, name="mine", files=None, root="profiles"):
        at = tmp_path / "home" / ".repofiles" / root / name
        at.mkdir(parents=True, exist_ok=True)
        (at / "profile.toml").write_text(text)
        for f, body in (files or {}).items():
            (at / f).parent.mkdir(parents=True, exist_ok=True)
            (at / f).write_text(body)
        return profile.load([name]) if root == "profiles" else None

    return do
