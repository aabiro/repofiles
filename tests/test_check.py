import pytest
from conftest import git

from repofiles.check import check, matches, message_faults, secrets_in
from repofiles.profile import load


def states(p, repo, **k):
    return {r.name: r.state for r in check(p, repo, **k)}


def said(p, repo, name):
    return next(r.said for r in check(p, repo) if r.name == name)


@pytest.mark.parametrize(
    "message,ok",
    [
        ("feat: add login", True),
        ("fix(api)!: stop the leak", True),
        ("Merge branch 'x'", True),
        ("fixup! feat: x", True),
        ("feat: add login\n\nBecause people asked.", True),
        ("# a comment\nfeat: add login", True),
        ("add login", False),
        ("wow: add login", False),
        ("feat: add login.", False),
        ("feat:add", False),
        ("", False),
        ("feat: " + "x" * 80, False),
        ("feat: add login\nno gap", False),
        ("WIP feat: x", False),
    ],
)
def test_messages(message, ok):
    assert (not message_faults(load(["base", "conventional"]), message)) is ok


def test_message_extras(profile_of):
    p = profile_of('[commits]\nbody_required = true\nticket = "[A-Z]+-\\\\d+"\nsignoff = true\ntrailers = ["Reviewed-by"]\nscopes = ["api"]\nstyle = "conventional"')
    assert len(message_faults(p, "feat(web): x")) == 5
    assert not message_faults(p, "feat(api): x\n\nWhy, for AB-12.\n\nReviewed-by: Sam <s@example.com>\nSigned-off-by: Robin <r@example.com>")


SAMPLES = [
    "AKIA" + "ABCDEFGHIJKLMNOP",
    "ghp_" + "a" * 36,
    "sk_live_" + "a1" * 12,
    "sk-ant-" + "a" * 30,
    "-----BEGIN OPENSSH " + "PRIVATE KEY-----",
    "postgres://me:" + "hunter2zebra@db.acme.io/x",
    "hf_" + "a" * 34,
]


@pytest.mark.parametrize("secret", SAMPLES)
def test_secrets_are_found_and_never_repeated(put, secret):
    p, repo = load(["base"]), put({"a.txt": f"x\nkey = {secret}\n"})
    got = said(p, repo, "secrets.scan")
    assert "a.txt:2" in got and secret not in got


def test_what_is_not_a_secret():
    for line in (
        "https://example.com/a:b@c",
        "sk-learn",
        "postgres://$USER:$PASSWORD@host/db",
        "postgres://me:password@db.io/x",
        "redis://a:longenough@localhost:6379",
        SAMPLES[0] + " # repofiles:allow",
        "git@github.com:me/x.git",
        "AKIA short",
    ):
        assert not list(secrets_in(line, []))
    assert not list(secrets_in(SAMPLES[0], ["AKIAABC"]))


def test_paths():
    assert matches("a/b/key.pem", "*.pem") and matches("a/node_modules/x/y.js", "node_modules/") and matches("docs/x.md", "docs/*.md")
    assert not matches("my_node_modules/x", "node_modules/") and not matches("src/docs/x.md", "docs/*.md") and not matches(".env.example", ".env")


def test_a_bare_repo_is_told_what_is_missing(put):
    repo = put({"a.txt": "no newline", ".env": "X=1\n", "big.bin": b"\0" * 6_000_000, "w.txt": b"a\r\nb\r\n"})
    got = states(load(["base"]), repo)
    for name in ("files.required", "files.forbidden", "files.ignored", "files.max_mb", "files.final_newline", "files.line_endings", "git.config"):
        assert got[name] == "fail", name


def test_an_empty_repo_does_not_crash(folder):
    from repofiles.repo import Repo

    for name in ("solo", "team", "open-source", "strict"):
        assert check(load([name]), Repo(folder))


CI = """on: push
jobs:
  a:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
  b:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - uses: ./local
      - uses: x/y@{sha} # v1
"""


def test_workflows(put):
    repo = put({".github/workflows/a.yml": CI.format(sha="a" * 40)})
    p = load(["ci"])
    assert "actions/checkout@v7" in said(p, repo, "ci.pinned_actions") and "x/y" not in said(p, repo, "ci.pinned_actions")
    assert said(p, repo, "ci.timeouts").endswith("a in a.yml")
    got = states(p, repo)
    assert got["ci.permissions"] == "fail" and got["ci.no_pull_request_target"] == "ok" and got["deps.updates"] == "fail"
    repo = put({".github/workflows/a.yml": "on: pull_request_target\npermissions: {}\njobs: {}\n"})
    got = states(p, repo)
    assert got["ci.no_pull_request_target"] == "fail" and got["ci.permissions"] == "ok"


def test_old_commits_are_left_alone(put, folder, tmp_path):
    repo = put({"a": "a\n"}, "whatever we did before.")
    git(tmp_path, "init", "-q", "--bare", "far.git")
    git(folder, "remote", "add", "origin", str(tmp_path / "far.git"))
    git(folder, "push", "-q", "origin", "main")
    p = load(["conventional"])
    assert states(p, repo)["commits"] == "skip"
    put({"b": "b\n"}, "bad one")
    assert states(p, repo)["commits"] == "fail"


def test_changelog_readme_and_lockfile(put, folder):
    repo = put({"CHANGELOG.md": "## 1.0.0\n", "README.md": "# x\n## Quick start\n## License\n", "package.json": "{}\n"})
    git(folder, "tag", "v1.0.0")
    got = states(load(["open-source", "node"]), repo)
    assert got["releases.changelog"] == "ok" and got["readme.sections"] == "ok" and got["releases.tag"] == "ok" and got["deps.lockfile"] == "fail"
    git(folder, "tag", "v1.1")
    assert states(load(["open-source"]), repo)["releases.tag"] == "fail"


def test_a_half_done_merge_is_seen(put):
    repo = put({"a.txt": "<" * 7 + " HEAD\na\n" + "=" * 7 + "\nb\n" + ">" * 7 + " x\n"})
    assert states(load(["base"]), repo)["files.conflicts"] == "fail"


def test_a_half_done_merge_is_seen_with_windows_line_endings(put):
    repo = put({"a.txt": b"<<<<<<< HEAD\r\na\r\n=======\r\nb\r\n>>>>>>> x\r\n", "b.txt": b"=======\r\nonly a line of signs\r\n"})
    assert states(load(["base"]), repo)["files.conflicts"] == "fail"
    found = said(load(["base"]), repo, "files.conflicts")
    assert "a.txt" in found and "b.txt" not in found


def test_commands_run_only_when_asked(put, folder, profile_of):
    p = profile_of(
        '[checks.good]\nrun = "echo hi > ran"\n[checks.bad]\nrun = "echo oops; exit 3"\nwhen = ["pre-push"]\n[checks.slow]\nrun = "sleep 5"\nminutes = 0.01\n[checks.away]\nrun = "true"\nfolder = ".."'
    )
    repo = put({"a": "a\n"})
    check(p, repo)
    assert not (folder / "ran").exists()
    got = states(p, repo, run=True)
    assert (folder / "ran").exists()
    assert [got[f"checks.{n}"] for n in ("good", "bad", "slow", "away")] == ["ok", "fail", "fail", "fail"]
    assert "checks.bad" not in states(p, repo, run=True, when="ci")


def test_it_says_what_apply_can_fix(put):
    """Whatever is marked as fixed by apply really is."""
    from repofiles.apply import Setup

    p = load(["solo", "python"])
    repo = put({"README.md": "# x\n", ".gitignore": ".env\n.venv/\n__pycache__/\n", "a.pem": "x\n"}, "add things")
    before = {r.name for r in check(p, repo) if r.fixable}
    assert before == {"git.config", "agents.read_first", "agents.write", "ci.workflows", "deps.updates"}
    for s in Setup(p, repo).steps():
        if s.do:
            s.do()
    put({}, None)
    after = {r.name for r in check(p, repo) if r.state == "fail"}
    assert not before & after and "files.forbidden" in after
