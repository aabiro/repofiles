"""Write safeguards run against files in the test's private Git repositories."""

import ntpath
import os
import stat
import tempfile
from pathlib import Path

import pytest

from repofiles import gateway, profile, safeio
from repofiles.apply import END, START, Setup
from repofiles.cli import main
from repofiles.schema import Mistake


def run(p, repo, force=False):
    for step in Setup(p, repo, force).steps():
        if step.do:
            step.do()


def test_private_markdown_and_backups_stay_private(put, profile_of):
    original = b"# Project  \r\n\r\nKeep me.  \r\n"
    repo = put({"AGENTS.md": original, "CLAUDE.md": original})
    p = profile_of('[agents]\nwrite = true\nclaude = true\nrules = ["page"]', files={"agents/page.md": "Run tests."})
    for name in ["AGENTS.md", "CLAUDE.md"]:
        (repo.root / name).chmod(0o600)
    run(p, repo)
    assert not Setup(p, repo).steps()
    for name in ["AGENTS.md", "CLAUDE.md"]:
        file = repo.root / name
        assert original in file.read_bytes()
        assert b"\n" not in file.read_bytes().replace(b"\r\n", b"")
        (copy,) = (repo.common / "repofiles/before").rglob(name)
        assert copy.read_bytes() == original
        if os.name != "nt":
            assert stat.S_IMODE(file.stat().st_mode) == stat.S_IMODE(copy.stat().st_mode) == 0o600


def test_edited_block_is_only_replaced_after_explicit_force(put, profile_of):
    repo = put({"AGENTS.md": "# Local rules\n"})
    p = profile_of('[agents]\nwrite = true\nrules = ["page"]', files={"agents/page.md": "Run tests."})
    run(p, repo)
    file = repo.root / "AGENTS.md"
    edited = file.read_bytes().replace(b"Run tests.", b"Run the small test first.")
    file.write_bytes(edited)
    steps = Setup(p, repo).steps()
    assert len(steps) == 1 and steps[0].do is None
    run(p, repo)
    assert file.read_bytes() == edited
    run(p, repo, True)
    assert file.read_bytes().startswith(b"# Local rules") and b"Run tests." in file.read_bytes()
    assert edited in [f.read_bytes() for f in (repo.common / "repofiles/before").rglob("AGENTS.md")]


@pytest.mark.parametrize("markers", [END + START, START, END, START + START + END, START + END + END])
def test_malformed_markers_never_rewrite_owners_text(put, profile_of, markers):
    repo = put({"AGENTS.md": markers})
    p = profile_of("[agents]\nwrite = true")
    with pytest.raises(Mistake, match="markers"):
        Setup(p, repo, force=True).steps()
    assert (repo.root / "AGENTS.md").read_text() == markers


@pytest.mark.parametrize("at_start", [True, False])
def test_a_new_edit_after_the_plan_stops_the_write(put, profile_of, at_start):
    repo = put({"AGENTS.md": "# Local rules\n"} if at_start else {"README.md": "# Project\n"})
    p = profile_of("[agents]\nwrite = true")
    (step,) = Setup(p, repo).steps()
    file = repo.root / "AGENTS.md"
    file.write_text("My edit\n")
    with pytest.raises(Mistake, match="changed"):
        step.do()
    assert file.read_text() == "My edit\n"


@pytest.mark.skipif(os.name == "nt", reason="Unix permission bits")
def test_read_only_is_respected_even_on_force(put, profile_of):
    repo = put({"AGENTS.md": "# Local rules\n"})
    file = repo.root / "AGENTS.md"
    file.chmod(0o400)
    p = profile_of("[agents]\nwrite = true")
    with pytest.raises(Mistake, match="read-only"):
        run(p, repo, True)
    assert file.read_bytes() == b"# Local rules\n" and stat.S_IMODE(file.stat().st_mode) == 0o400


@pytest.mark.skipif(os.name == "nt", reason="Creating links may require privileges")
@pytest.mark.parametrize("path", ["AGENTS.md", ".github/repofiles.json", ".git/hooks/pre-commit", ".git/repofiles/written.json"])
@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_no_writes_or_permission_changes_through_links(put, profile_of, tmp_path, path, kind):
    repo = put({"README.md": "# Project\n"})
    outside = tmp_path / "personal"
    outside.write_bytes(b"{}\n")
    outside.chmod(0o600)
    link = repo.root / path
    link.parent.mkdir(parents=True, exist_ok=True)
    getattr(link, kind + "_to")(outside)
    p = profile_of("[agents]\nwrite = true\n[git]\nhooks = true")
    if path == ".github/repofiles.json":
        profile.assign(repo.key, ["mine"])
        assert main(["pack", "--repo", str(repo.root)]) == 2
    else:
        with pytest.raises(Mistake, match="link|shared"):
            run(p, repo, True)
    assert outside.read_bytes() == b"{}\n" and stat.S_IMODE(outside.stat().st_mode) == 0o600


@pytest.mark.skipif(os.name == "nt", reason="Creating links may require privileges")
def test_no_backups_through_a_directory_link(put, profile_of, tmp_path):
    repo = put({"AGENTS.md": "# Local rules\n"})
    p = profile_of("[agents]\nwrite = true")
    previous = repo.common / "repofiles" / "before"
    previous.parent.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    previous.symlink_to(elsewhere)
    with pytest.raises(Mistake, match="link"):
        run(p, repo)
    assert not any(elsewhere.iterdir()) and (repo.root / "AGENTS.md").read_text() == "# Local rules\n"


@pytest.mark.parametrize("name", gateway.PROGRAMS)
def test_unknown_script_is_never_registered(put, profile_of, name):
    program = gateway.PROGRAMS[name]
    repo = put({program.script: "# Owned by this project\n"})
    p = profile_of(f'arbiter = {{ method = "webauthn" }}\n[agents]\nkeep_out = ["LICENSE"]\n[agents.hooks.{name}]\nwrite = true')
    run(p, repo)
    assert (repo.root / program.script).read_text() == "# Owned by this project\n"
    assert not (repo.root / program.file).exists()


@pytest.mark.parametrize("name", ["/tmp/out", r"\out", "C:out", "D:/out", r"\\server\share\out", r"sub\..\out", r"sub\.GiT\config"])
def test_destinations_must_be_relative_on_every_platform(tmp_path, name):
    root = tmp_path / "checkout"
    root.mkdir()
    with pytest.raises(Mistake, match="safe place"):
        safeio.local(root, name)
    assert not list(root.iterdir())


@pytest.mark.parametrize("name", ["file:stream", "dir/NUL.txt", "dir./file", ".git /config"])
def test_windows_reserved_names_are_refused(tmp_path, name, monkeypatch):
    class Windows:
        name = "nt"
        path = ntpath

    monkeypatch.setattr(safeio, "os", Windows)
    assert safeio.local(tmp_path, "docs/guide.md") == tmp_path / "docs/guide.md"
    with pytest.raises(Mistake, match="safe place"):
        safeio.local(tmp_path, name)


def test_failed_write_keeps_the_old_file_and_mode(tmp_path, monkeypatch):
    file = tmp_path / "settings.json"
    file.write_bytes(b"{}\n")
    before = file.stat()
    entries = set(tmp_path.iterdir())

    create, unlink = tempfile.NamedTemporaryFile, Path.unlink
    opened = []

    def track(*args, **kwargs):
        stream = create(*args, **kwargs)
        opened.append(stream)
        return stream

    def check_closed(path, **kwargs):
        assert path == Path(opened[0].name) and opened[0].closed
        return unlink(path, **kwargs)

    def stop(fd):
        raise OSError("out of space")

    monkeypatch.setattr(tempfile, "NamedTemporaryFile", track)
    monkeypatch.setattr(Path, "unlink", check_closed)
    monkeypatch.setattr(os, "fsync", stop)
    with pytest.raises(OSError, match="out of space"):
        safeio.write(file, b'{"changed": true}')
    assert file.read_bytes() == b"{}\n" and file.stat().st_mode == before.st_mode
    assert set(tmp_path.iterdir()) == entries


def test_record_and_pack_cannot_replace_unrelated_work(put, tmp_path):
    repo = put({"README.md": "# Project\n"})
    args = ["--repo", str(repo.root)]
    assert main(["use", "base", *args]) == 0
    personal = tmp_path / "work.json"
    personal.write_bytes(b"{}\n")
    assert main(["check", *args, "--record", str(personal)]) == 2
    assert personal.read_bytes() == b"{}\n"
    pack = repo.root / ".github/repofiles.json"
    pack.parent.mkdir()
    pack.write_bytes(personal.read_bytes())
    assert main(["pack", *args]) == 2
    assert pack.read_bytes() == b"{}\n"


def test_repacking_saves_the_previous_valid_pack(put):
    repo = put({"README.md": "# Project\n"})
    args = ["--repo", str(repo.root)]
    assert main(["use", "base", *args]) == main(["pack", *args]) == 0
    pack = repo.root / ".github/repofiles.json"
    before = pack.read_bytes()
    assert main(["pack", *args]) == 0 and not (repo.common / "repofiles/before").exists()
    assert main(["use", "team", *args]) == main(["pack", *args]) == 0
    (copy,) = (repo.common / "repofiles/before").rglob(".github__repofiles.json")
    assert copy.read_bytes() == before and pack.read_bytes() != before


def test_two_writers_cannot_claim_the_same_rules_file(put, profile_of):
    repo = put({"README.md": "# Project\n"})
    p = profile_of('[files.copy]\n"AGENTS.md" = "mine"\n[agents]\nwrite = true', files={"files/mine": "Keep this.\n"})
    with pytest.raises(Mistake, match="both"):
        Setup(p, repo).steps()
    assert not (repo.root / "AGENTS.md").exists()
