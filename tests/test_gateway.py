"""The repofiles gateway for Claude Code, Codex and Gemini CLI.

First what its script lets through and what it refuses. Then its one entry in a JSON file the repo's owner may already have.
Last, what `apply` and `check` make of both in a repo.
The tool calls here are made up from the vendors' documentation. None of the three programs was run.
"""

import ast
import hashlib
import inspect
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import git

from repofiles import copilot_hook, gateway, gateway_hook
from repofiles.apply import Setup, copilot_files
from repofiles.check import Result, check
from repofiles.cli import main
from repofiles.profile import Profile, pack, unpack
from repofiles.repo import Repo
from repofiles.schema import PROGRAMS, Mistake

KEEP_OUT = ["LICENSE", ".github/workflows/", "*.lock", "docs/private/*.md", "straße.md"]
SECRET = "do-not-repeat-this"  # stands for what an agent writes: the gateway must never print it
LET, PATH, TOOL = "", "agents.keep_out", "deny_tools"

# A tool the profile denies, the shell, and a tool that only reads, as each program calls them.
WORDS = {
    "claude": {"denied": "WebFetch", "shell": "Bash", "read": "Read"},
    "codex": {"denied": "update_plan", "shell": "Bash", "read": "mcp__fs__read"},
    "gemini": {"denied": "google_web_search", "shell": "run_shell_command", "read": "read_file"},
}

# One table for every program: what an agent tries, and what the gateway says to it. A path is seen from the top of the repo.
TABLE = [
    ("edit", "src/main.py", LET),
    ("edit", "docs/new/page.md", LET),  # in a folder that is not there yet
    ("edit", "LICENSE", PATH),
    ("edit", "license", PATH),  # capital letters do not count
    ("edit", "src/../LICENSE", PATH),
    ("edit", ".github/workflows/deploy.yml", PATH),
    ("edit", "vendor/pkg/deps.lock", PATH),
    ("edit", "docs/private/plan.md", PATH),
    ("edit", "docs/public/plan.md", LET),
    ("edit", "Straße.md", PATH),
    ("edit", "LICENSE.txt", LET),
    ("edit", "../elsewhere/notes.txt", LET),  # outside the repo
    ("edit", "../elsewhere/LICENSE", LET),  # outside the repo, even under a protected name
    ("denied", "", TOOL),
    ("nearly denied", "", LET),  # a tool is denied by its exact name
    ("unknown", "LICENSE", LET),  # a tool the script has never heard of, such as another program's
    ("shell", "rm LICENSE", LET),  # shell tools are not judged
    ("read", "LICENSE", LET),
    ("nameless", "LICENSE", LET),  # a file tool whose call names no file the script can read
    ("patch", "*** Update File: src/main.py\n@@\n-a\n+b\n*** Update File: LICENSE\n@@\n-a\n+b", PATH),  # one ordinary and one protected file
    ("patch", "*** Update File: src/main.py\n*** Move to: .github/workflows/ci.yml\n@@\n-a\n+b", PATH),  # a move into a protected path
    ("patch", "*** Update File: deps.lock\n*** Move to: deps.txt\n@@\n-a\n+b", PATH),  # and a move out of one
    ("patch", "*** Add File: a.txt\n+a\n*** Update File: src/main.py\n@@\n-a\n+b\n*** Delete File: old.txt", LET),
    ("patch", "*** Environment ID: one\n*** Add File: a.txt\n+a", LET),  # a line that names no file
    ("patch", "  *** Delete File: LICENSE  ", PATH),  # Codex reads past spaces around a marker
    ("patch", "*** Update File: notes.md\n@@\n-a\n+*** Update File: LICENSE", LET),  # text of the file, not a line of the patch
    ("raw", b"", LET),
    ("raw", b"not JSON, and " + SECRET.encode(), LET),
    ("raw", b"[1, 2]", LET),
    ("raw", b"{}", LET),
    ("raw", b'{"tool_name": 7, "tool_input": {"file_path": "LICENSE"}}', LET),
    ("raw", b"\xff\xfe\x00", LET),
]


def spellings(program: str, root: Path, kind: str, what: str) -> list[tuple[str, object]]:
    """One thing an agent tries, in every way the program can say it: the name of the tool, and what goes into it."""
    words = WORDS[program]
    if kind in ("denied", "shell"):
        return [(words[kind], {"command": what})]
    if kind == "nearly denied":
        return [(words["denied"].swapcase(), {}), (words["denied"] + "s", {}), (" " + words["denied"], {})]
    if kind == "patch":
        return [("apply_patch", {"command": patch(what)})] if program == "codex" else []
    full = str(root / what)
    if kind == "read":
        return [(words["read"], {"file_path": full})]
    if kind == "unknown":
        return [("SomethingNew", {"file_path": full, "path": full, "command": f"*** Begin Patch\n*** Delete File: {what}\n*** End Patch"})]
    if program == "claude":  # a path always arrives in full
        tools = {"Edit": {"file_path": full, "old_string": "a", "new_string": SECRET}, "Write": {"file_path": full, "content": SECRET}}
        tools |= {"MultiEdit": {"file_path": full, "edits": [{"old_string": "a", "new_string": SECRET}]}, "NotebookEdit": {"notebook_path": full, "new_source": SECRET}}
        return [(tool, {"path": full} if kind == "nameless" else args) for tool, args in tools.items()]
    if program == "gemini":  # a path may be given from the working folder
        tools = [
            ("replace", {"file_path": what, "old_string": "a", "new_string": SECRET}),
            ("write_file", {"file_path": what, "content": SECRET}),
            ("write_file", {"file_path": full, "content": SECRET}),
        ]
        return [(tool, {"path": full} if kind == "nameless" else args) for tool, args in tools]
    if kind == "nameless":
        return [("apply_patch", {"command": 7}), ("apply_patch", {"input": patch(f"*** Delete File: {what}")}), ("apply_patch", {"command": "no patch here"})]
    edits = [f"*** Update File: {what}\n@@\n-a\n+{SECRET}", f"*** Add File: {what}\n+{SECRET}", f"*** Delete File: {what}", f"*** Update File: other.txt\n*** Move to: {what}\n@@\n-a\n+b"]
    return [("apply_patch", {"command": patch(body)}) for body in edits]


def patch(body: str) -> str:
    return f"*** Begin Patch\n{body}\n*** End Patch\n"


def event(program: str, root: Path, tool: str, args: object, **more: object) -> bytes:
    said = {"session_id": "one", "transcript_path": None, "cwd": str(root), "hook_event_name": gateway.PROGRAMS[program].event, "tool_name": tool, "tool_input": args}
    return json.dumps(said | more).encode()


def ask(root: Path, program: str, said: bytes, cwd: Path | None = None) -> tuple[int, bytes, bytes]:
    """Run the script as a program would: the tool call on stdin, and nothing else. What comes back is the exit code, stdout and stderr."""
    result = subprocess.run([sys.executable, "-I", str(root / gateway.PROGRAMS[program].script)], input=said, capture_output=True, cwd=cwd or root)
    return result.returncode, result.stdout, result.stderr.replace(b"\r\n", b"\n")  # Windows ends a line of text with two bytes


def judged(root: Path, program: str, said: bytes, verdict: str, cwd: Path | None = None) -> None:
    code, out, err = ask(root, program, said, cwd)
    if verdict == LET:
        assert (code, out, err) == (0, b"", b""), said
        return
    sentence = err.decode("ascii")
    assert code == 2 and not out, (code, out, said)
    assert sentence.startswith("The repofiles gateway refused") and sentence.endswith(".\n") and sentence.count("\n") == 1 and ". " not in sentence, sentence
    assert verdict in sentence and SECRET not in sentence and "Traceback" not in sentence, sentence


def gateway_in(root: Path, program: str, keep_out: list[str] = KEEP_OUT) -> Path:
    """A folder that looks like a repo with one program's gateway in it. The script only has to know where it lies."""
    path = root / gateway.PROGRAMS[program].script
    path.parent.mkdir(parents=True)
    path.write_text(gateway.script(program, keep_out, [WORDS[program]["denied"]]), encoding="utf-8", newline="\n")
    return root


@pytest.fixture(scope="module")
def repos(tmp_path_factory):
    top = tmp_path_factory.mktemp("gateway")
    return {program: gateway_in(top / program / "repo", program) for program in gateway.PROGRAMS}


@pytest.mark.parametrize("program", list(gateway.PROGRAMS))
@pytest.mark.parametrize(("kind", "what", "verdict"), TABLE)
def test_the_same_table_for_every_program(repos, program, kind, what, verdict):
    root = repos[program]
    if kind == "raw":
        return judged(root, program, what, verdict)
    for tool, args in spellings(program, root, kind, what):
        judged(root, program, event(program, root, tool, args), verdict)


@pytest.mark.parametrize("program", ["codex", "gemini"])
def test_a_path_starts_at_the_working_folder(repos, program):
    """Codex and Gemini CLI may name a file from the folder the call works in. Claude Code always sends the full path."""
    root = repos[program]
    for cwd, what, verdict in [
        (root / "src", "../LICENSE", PATH),
        (root / "docs", "private/plan.md", PATH),
        (root / "src", "private/plan.md", LET),
        (root.parent, "LICENSE", LET),
        (root.parent, "repo/LICENSE", PATH),
    ]:
        for tool, args in spellings(program, Path(""), "edit", what)[:2]:
            judged(root, program, event(program, root, tool, args, cwd=str(cwd)), verdict)
    tool, args = spellings(program, Path(""), "edit", "LICENSE")[0]
    said = json.loads(event(program, root, tool, args))
    del said["cwd"]  # no working folder is said, so it is the one the script runs in
    judged(root, program, json.dumps(said).encode(), PATH, cwd=root)
    judged(root, program, json.dumps(said).encode(), LET, cwd=root.parent)


def test_the_folders_above_the_repo_may_be_spelled_otherwise(repos):
    """On macOS and Windows capital letters do not tell two folders apart. The script cannot know, so it never counts them."""
    root = repos["claude"]
    loud = Path(str(root).upper())
    for tool, args in spellings("claude", loud, "edit", "LICENSE"):
        judged(root, "claude", event("claude", root, tool, args), PATH)
    judged(root, "claude", event("claude", root, "Write", {"file_path": root.as_posix() + "/LICENSE", "content": SECRET}), PATH)
    judged(root, "claude", event("claude", root, "Write", {"file_path": str(root) + os.sep, "content": SECRET}), LET)  # the top itself is no file


@pytest.mark.skipif(os.name == "nt", reason="Windows symlinks may require additional privileges")
@pytest.mark.parametrize("program", list(gateway.PROGRAMS))
def test_links_are_followed(tmp_path, program):
    root, door = gateway_in(tmp_path / "real" / "repo", program), tmp_path / "door" / "repo"
    (tmp_path / "door").symlink_to(tmp_path / "real")
    (root / "LICENSE").write_text("original\n")
    (root / "alias").symlink_to("LICENSE")
    (root / ".github").mkdir()
    (root / "shortcut").symlink_to(root / ".github")
    (root / "away").symlink_to(tmp_path)
    for seen, what, verdict in [(root, "alias", PATH), (root, "shortcut/workflows/ci.yml", PATH), (root, "away/notes.txt", LET), (door, "LICENSE", PATH), (door, "src/main.py", LET)]:
        for tool, args in spellings(program, seen, "edit", what)[:2]:
            judged(root, program, event(program, seen, tool, args), verdict)
    tool, args = spellings(program, root, "edit", "LICENSE")[0]
    judged(door, program, event(program, root, tool, args), PATH)  # the script itself is reached through a link, and the file is not


def test_a_refusal_says_the_rule_and_nothing_it_was_told(repos):
    root = repos["claude"]
    said = event("claude", root, "Write", {"file_path": str(root / ".github" / "workflows" / "private-name.yml"), "content": SECRET}, user_email="robin@example.com")
    assert ask(root, "claude", said) == (
        2,
        b"",
        b"The repofiles gateway refused this edit because it changes a path that matches '.github/workflows/' in agents.keep_out, "
        b"so leave that path as it is and ask the repository's owner before changing it.\n",
    )
    assert ask(root, "claude", event("claude", root, "WebFetch", {"url": "https://example.com/" + SECRET})) == (
        2,
        b"",
        b"The repofiles gateway refused this call because the tool 'WebFetch' is in deny_tools for this repository, so do the work another way or ask the repository's owner.\n",
    )


@pytest.mark.parametrize("program", list(gateway.PROGRAMS))
def test_the_script_is_plain_ascii_and_reads_as_python_3_9(program):
    """It is copied into other repos, where an old Python and a Windows code page must both read it. The rules can hold any letter."""
    keep_out, deny_tools = ["straße.md", "café/", "\U0001f512.txt", 'it\'s "quoted"\\'], ["a'b", 'c"d']
    text = gateway.script(program, keep_out, deny_tools)
    assert text.isascii() and text.endswith("\n") and "\r" not in text
    rules = {line.targets[0].id: line.value for line in ast.parse(text, feature_version=(3, 9)).body if isinstance(line, ast.Assign)}
    assert [ast.literal_eval(rules[name]) for name in ("PROGRAM", "KEEP_OUT", "DENY_TOOLS")] == [program, keep_out, deny_tools]
    assert gateway.unchanged(text) and not gateway.unchanged(text + "import this\n") and not gateway.unchanged(text.replace("return 2", "return 0"))
    shared = Path(gateway_hook.__file__).read_bytes()
    assert shared.isascii() and len(gateway.RULES.findall(shared.decode())) == 3  # the three lines that apply writes, and no other line like them


@pytest.mark.skipif(os.name == "nt", reason="closing a stream before a program starts is done differently on Windows")
def test_a_refusal_stands_when_nobody_listens(repos):
    """With stderr closed the sentence is lost. The exit code is what refuses, so it must not change."""
    root = repos["gemini"]
    said = event("gemini", root, "write_file", {"file_path": "LICENSE", "content": SECRET})
    for closed in (1, 2):
        result = subprocess.run([sys.executable, "-I", str(root / gateway.PROGRAMS["gemini"].script)], input=said, cwd=root, preexec_fn=lambda fd=closed: os.close(fd))
        assert result.returncode == 2


def test_paths_match_as_they_do_for_copilot():
    """One list, `agents.keep_out`, means the same to every hook. So the two scripts must not drift apart."""
    for name in ("same", "matches"):
        assert inspect.getsource(getattr(gateway_hook, name)) == inspect.getsource(getattr(copilot_hook, name))


def test_a_script_that_is_gone_refuses_every_call(tmp_path):
    """Python itself ends with code 2 when it can't open a script, and code 2 is what refuses. The docs warn about it."""
    result = subprocess.run([sys.executable, "-I", str(tmp_path / "hooks" / gateway.SCRIPT)], input=b"{}", capture_output=True)
    assert result.returncode == 2 and not result.stdout


@pytest.mark.skipif(os.name == "nt", reason="the entry is a line for a POSIX shell")
def test_claudes_entry_finds_the_script_without_its_variable(tmp_path, monkeypatch):
    """Other programs run the entry in `.claude/settings.json` too, and not all of them are known to set CLAUDE_PROJECT_DIR.
    If the script were not found then, every call would be refused. So the entry asks Git where the top of the repo is."""
    root = gateway_in(tmp_path / "repo", "claude")
    git(root, "init", "-q")
    (root / "deep" / "down").mkdir(parents=True)
    command = gateway.PROGRAMS["claude"].command.replace("python3", shlex.quote(sys.executable), 1)
    protected, plain = (event("claude", root, "Write", {"file_path": str(root / name)}) for name in ("LICENSE", "notes.txt"))

    def run(said: bytes, cwd: Path) -> int:
        return subprocess.run(["sh", "-c", command], input=said, capture_output=True, cwd=cwd).returncode

    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    assert [run(protected, root), run(plain, root), run(protected, root / "deep" / "down")] == [2, 0, 2]  # found through Git, from any folder of the repo
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(root))
    assert [run(protected, tmp_path), run(plain, tmp_path)] == [2, 0]  # found through the variable, as Claude Code sets it


# The gateway's one entry, in a JSON file that the repo's owner may already have.

EACH = pytest.mark.parametrize("program", list(gateway.PROGRAMS))


def theirs(program: str) -> dict:
    """A file as an owner might keep it: keys before and after `hooks`, hooks of their own, and a letter that is not ASCII."""
    mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": "./mine.sh", "statusMessage": "Prüfe"}]}
    hooks = {"Stop": [{"hooks": [{"type": "command", "command": "./done.sh"}]}], gateway.PROGRAMS[program].event: [mine], "disabled": ["an-old-hook"]}
    return {"$schema": "https://example.com/settings.json", "permissions": {"allow": ["Bash(npm test)"], "deny": []}, "hooks": hooks, "model": "one-of-theirs"}


def as_written(data: dict, indent: int = 2) -> bytes:
    return (json.dumps(data, indent=indent, ensure_ascii=False) + "\n").encode()


def test_the_entries_are_as_the_vendors_document_them():
    assert gateway.by_hand("claude") == (
        '{\n  "hooks": {\n    "PreToolUse": [\n      {\n        "matcher": "*",\n        "hooks": [\n          {\n            "type": "command",\n'
        '            "command": "python3 -I \\"${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel)}/.claude/hooks/repofiles_gateway.py\\""\n          }\n        ]\n      }\n    ]\n  }\n}\n'
    )
    codex = {"type": "command", "command": 'python3 -I "$(git rev-parse --show-toplevel)/.codex/hooks/repofiles_gateway.py"'}
    assert json.loads(gateway.by_hand("codex")) == {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [codex]}]}}
    gemini = {"name": "repofiles-gateway", "type": "command", "command": "python3 -I $GEMINI_PROJECT_DIR/.gemini/hooks/repofiles_gateway.py"}
    assert json.loads(gateway.by_hand("gemini")) == {"hooks": {"BeforeTool": [{"matcher": "*", "hooks": [gemini]}]}}
    assert [gateway.PROGRAMS[program].script for program in gateway.PROGRAMS] == [".claude/hooks/repofiles_gateway.py", ".codex/hooks/repofiles_gateway.py", ".gemini/hooks/repofiles_gateway.py"]


@EACH
def test_one_entry_goes_in_and_comes_out_again(program):
    """Whichever way round, nothing but the gateway's own entry changes."""
    before, alone = as_written(theirs(program), indent=4).decode(), gateway.by_hand(program)
    with_it = gateway.registered(before, program, True)
    assert json.loads(with_it)["hooks"][gateway.PROGRAMS[program].event][-1] == gateway.entry(program)
    assert gateway.registered(with_it, program, True) == with_it and gateway.registered(with_it, program, False) == as_written(theirs(program)).decode()
    assert gateway.registered(before, program, False) == before  # nothing of its own is there, so not even the layout changes
    assert gateway.registered(None, program, True) == alone and gateway.registered(alone, program, False) is None and gateway.registered(None, program, False) is None


NOT_AS_DOCUMENTED = [
    ("", "isn't plain JSON, at line 1, column 1"),
    ('{"hooks": {},}', "isn't plain JSON, at line 1, column 1"),  # a comma after the last item
    ('{\n  // mine\n  "hooks": {}\n}', "isn't plain JSON, at line 2, column 3"),  # a comment
    ('{"model": "a", "model": "b"}', 'has the key "model" twice'),  # one of the two would be lost
    ('{"limit": NaN}', "isn't plain JSON: it holds NaN"),  # Python reads this, and JSON does not have it
    ('["hooks"]', "should hold one JSON object"),
    ('{"hooks": []}', "doesn't keep its hooks the way"),
    ('{"hooks": {"EVENT": {}}}', "doesn't keep its hooks the way"),
    ('{"hooks": {"EVENT": ["mine.sh"]}}', "doesn't keep its hooks the way"),
    ('{"hooks": {"EVENT": [{"matcher": "Bash"}]}}', "doesn't keep its hooks the way"),
    ('{"hooks": {"EVENT": [{"hooks": ["mine.sh"]}]}}', "doesn't keep its hooks the way"),
    ("[" * 100_000, "is nested too deeply to read"),
]


@EACH
@pytest.mark.parametrize(("text", "why"), NOT_AS_DOCUMENTED)
def test_a_file_that_is_not_as_documented_is_never_written_again(program, text, why):
    """With the hook switched on or off: no new text comes back, only what is in the way."""
    for on in (True, False):
        with pytest.raises(Mistake, match=why):
            gateway.registered(text.replace("EVENT", gateway.PROGRAMS[program].event), program, on)


def test_what_json_cannot_write_again_is_not_written():
    huge = '{"limit": 1e999}'  # Python reads it as infinity, and would write a word that is no JSON
    assert gateway.registered(huge, "claude", False) == huge
    with pytest.raises(Mistake, match="too large to write again"):
        gateway.registered(huge, "claude", True)
    half = gateway.registered('{"note": "caf\\u00e9 \\ud83d"}', "claude", True)  # half a pair of surrogates can't be UTF-8, so it stays an escape
    assert half.isascii() and json.loads(half.encode("utf-8"))["note"] == "café \ud83d"


# What apply and check make of the script and the entry in a repo.

AS_IN_0_3_0 = {
    ".github/hooks/repofiles.py": "3ef6262c9f5c9cd7f098c20d273a1aa03dd04fbd9c5b3181bdc7504ecdd9a153",
    ".github/hooks/repofiles.json": "7ca7b21ba56bc7bba8bfe6ba165bb8373380f8a24f4162c85733adb5816a1edd",
}


def profile_for(profile_of, program: str, write: str = "true", keep_out: str = '["LICENSE", ".github/workflows/"]') -> Profile:
    return profile_of(f'[agents]\nkeep_out = {keep_out}\n\n[agents.hooks.{program}]\nwrite = {write}\ndeny_tools = ["{WORDS[program]["denied"]}"]\n')


def do(p: Profile, repo: Repo, **how: bool) -> list[str]:
    steps = Setup(p, repo, **how).steps()
    for step in steps:
        if step.do:
            step.do()
    return [step.said for step in steps]


def found(p: Profile, repo: Repo, program: str) -> Result | None:
    return next((r for r in check(p, repo) if r.name == f"agents.hooks.{program}"), None)


def test_the_programs_are_the_ones_a_profile_can_name():
    assert ("copilot", *gateway.PROGRAMS) == PROGRAMS


@EACH
def test_a_new_file_holds_the_entry_and_nothing_else(put, profile_of, tmp_path, program):
    repo, where = put({"README.md": "# Project\n"}), gateway.PROGRAMS[program]
    p = profile_for(profile_of, program)
    assert do(p, repo) == [f"Add {where.script}", f"Add {where.file}"]
    assert (repo.root / where.file).read_bytes() == gateway.by_hand(program).encode()
    assert (repo.root / where.script).read_bytes() == gateway.script(program, ["LICENSE", ".github/workflows/"], [WORDS[program]["denied"]]).encode()
    assert do(p, repo) == []  # twice changes nothing
    assert found(p, repo, program).state == "fail"  # new files still need staging
    repo.git("add", "-A")
    assert found(p, repo, program).state == "ok"
    saved = tmp_path / "pack.json"
    saved.write_text(pack(p), encoding="utf-8")
    assert found(unpack(saved), repo, program).state == "ok"  # a build server reads the same from a pack
    assert found(profile_for(profile_of, program, keep_out='["other/"]'), repo, program).state == "fail"
    for kind, what, verdict in [("edit", "LICENSE", PATH), ("edit", "src/main.py", LET), ("denied", "", TOOL)]:  # and the script it wrote judges
        for tool, args in spellings(program, repo.root, kind, what):
            judged(repo.root, program, event(program, repo.root, tool, args), verdict)


@EACH
def test_the_owners_file_keeps_everything_and_gains_one_entry(put, profile_of, program):
    where, before = gateway.PROGRAMS[program], theirs(program)
    repo = put({where.file: as_written(before, indent=4)})
    file, p = repo.root / where.file, profile_for(profile_of, program)
    file.chmod(0o600)
    assert do(p, repo) == [f"Add {where.script}", f"Add the repofiles gateway to {where.file}"]
    written = file.read_bytes()
    after = json.loads(written)
    assert list(after) == list(before) and list(after["hooks"]) == list(before["hooks"])  # every key, in its place
    assert after["hooks"][where.event] == [*before["hooks"][where.event], gateway.entry(program)]
    assert after | {"hooks": after["hooks"] | {where.event: before["hooks"][where.event]}} == before
    assert written == as_written(after) and "Prüfe".encode() in written  # two spaces, one new line at the end, and their letters as they wrote them
    assert os.name == "nt" or file.stat().st_mode & 0o777 == 0o600  # and it is no more open to others than it was
    assert [kept.read_bytes() for kept in (repo.common / "repofiles" / "before").rglob(where.file.replace("/", "__"))] == [as_written(before, indent=4)]
    assert do(p, repo) == [] and file.read_bytes() == written
    file.write_bytes(as_written(after, indent=4))  # the owner lays the file out their own way again: nothing in it has to change
    assert do(p, repo) == [] and file.read_bytes() == as_written(after, indent=4)


@EACH
@pytest.mark.parametrize("mine", [b'{"theme": "theirs",}\n', b'{"hooks": ["theirs"]}\n', b'{"theme": "caf\xe9"}\n'])  # no JSON, no hooks as documented, no UTF-8
def test_a_file_it_cannot_read_is_left_as_it_is_and_reported(put, profile_of, program, mine):
    where = gateway.PROGRAMS[program]
    repo = put({where.file: mine})
    p = profile_for(profile_of, program)
    script, left = Setup(p, repo).steps()
    assert script.said == f"Add {where.script}" and left.do is None and left.said.startswith(f"Left {where.file} alone: it ")
    assert all(line in left.said for line in gateway.by_hand(program).splitlines())  # the exact entry to add by hand
    assert len(do(p, repo)) == 2 and len(do(p, repo)) == 1
    assert (repo.root / where.file).read_bytes() == mine and (repo.root / where.script).is_file()
    repo.git("add", "-A")
    said = found(p, repo, program)
    assert said.state == "fail" and said.said.startswith(f"{where.file} ") and gateway.by_hand(program).rstrip() in said.said
    off = profile_for(profile_of, program, write="false")
    assert found(off, repo, program).fixable  # nothing of the gateway's is in that file, and apply can take the script away
    named = mine + where.script.encode()  # the file names the script somewhere, and still can't be read
    (repo.root / where.file).write_bytes(named)
    assert not found(off, repo, program).fixable and where.file in found(off, repo, program).said
    script, left = Setup(off, repo).steps()
    assert script.said == f"Remove {where.script}" and left.do is None and left.said.startswith(f"Left {where.file} alone: it ") and "out of it yourself" in left.said
    assert len(do(off, repo)) == 2 and (repo.root / where.file).read_bytes() == named and not (repo.root / where.script).exists()


@EACH
def test_an_entry_of_its_own_is_put_right_where_it_is(put, profile_of, program):
    where = gateway.PROGRAMS[program]
    one, two, three = ({"matcher": name, "hooks": [{"type": "command", "command": f"./{name}.sh"}]} for name in ("one", "two", "three"))
    old = {"matcher": "Edit|Write", "hooks": [{"type": "command", "command": f"python3 {where.script}", "timeout": 5}]}
    beside = {"matcher": "three", "hooks": [{"type": "command", "command": f"sh ./{gateway.SCRIPT}"}, *three["hooks"]]}
    repo = put({where.file: as_written({"hooks": {where.event: [one, old, two, beside, gateway.entry(program)]}})})
    p = profile_for(profile_of, program)
    assert do(p, repo) == [f"Add {where.script}", f"Update the repofiles gateway in {where.file}"]
    assert json.loads((repo.root / where.file).read_bytes()) == {"hooks": {where.event: [one, gateway.entry(program), two, three]}}
    assert do(p, repo) == []


@EACH
def test_switched_off_it_takes_away_only_its_own(put, profile_of, program):
    where, before = gateway.PROGRAMS[program], theirs(program)
    repo = put({where.file: as_written(before, indent=4)})
    do(profile_for(profile_of, program), repo)
    repo.git("add", "-A")
    script = (repo.root / where.script).read_bytes()
    off = profile_for(profile_of, program, write="false")
    said = found(off, repo, program)
    assert said.state == "fail" and said.fixable and where.script in said.said and where.file in said.said
    assert do(off, repo) == [f"Remove {where.script}", f"Take the repofiles gateway out of {where.file}"]
    assert (repo.root / where.file).read_bytes() == as_written(before) and not (repo.root / where.script).exists()
    assert [kept.read_bytes() for kept in (repo.common / "repofiles" / "before").rglob("*" + gateway.SCRIPT)] == [script]  # what it takes away, it keeps a copy of
    assert do(off, repo) == [] and found(off, repo, program) is None


@EACH
def test_a_copy_that_is_kept_is_never_written_over(put, profile_of, program, monkeypatch):
    """The folder of kept copies is named by the second. Switched on and off again within one second, both copies must be there
    afterwards: the owner's file as it was, and the file with the entry in it."""
    where, mine = gateway.PROGRAMS[program], as_written(theirs(program), indent=4)
    repo = put({where.file: mine})
    monkeypatch.setattr("repofiles.apply.time.strftime", lambda *_: "2026-12-27-140802")
    do(profile_for(profile_of, program), repo)
    with_it = (repo.root / where.file).read_bytes()
    do(profile_for(profile_of, program, write="false"), repo)
    before, name = repo.common / "repofiles" / "before", where.file.replace("/", "__")
    assert (before / "2026-12-27-140802" / name).read_bytes() == mine and (before / "2026-12-27-140802-2" / name).read_bytes() == with_it
    assert (repo.root / where.file).read_bytes() == as_written(theirs(program))


@EACH
def test_a_file_it_made_goes_again_when_nothing_else_is_in_it(put, profile_of, program):
    repo, where = put({"README.md": "# Project\n"}), gateway.PROGRAMS[program]
    do(profile_for(profile_of, program), repo)
    assert do(profile_for(profile_of, program, write="false"), repo) == [f"Remove {where.script}", f"Remove {where.file}: only the repofiles gateway was in it"]
    assert not (repo.root / where.file).exists() and not (repo.root / where.script).exists()
    do(profile_for(profile_of, program), repo)
    (repo.root / where.file).write_bytes(as_written(json.loads(gateway.by_hand(program)) | {"model": "one-of-theirs"}))
    assert do(profile_for(profile_of, program, write="false"), repo) == [f"Remove {where.script}", f"Take the repofiles gateway out of {where.file}"]
    assert (repo.root / where.file).read_bytes() == as_written({"model": "one-of-theirs"})


@EACH
def test_a_script_somebody_changed_by_hand_is_left_alone(put, profile_of, program):
    repo, where = put({"README.md": "# Project\n"}), gateway.PROGRAMS[program]
    do(profile_for(profile_of, program), repo)
    script, book, kept = repo.root / where.script, repo.common / "repofiles" / "written.json", repo.common / "repofiles" / "before"
    book.unlink()  # as in a teammate's clone, which never wrote the script itself
    assert do(profile_for(profile_of, program, keep_out='["LICENSE", "private/"]'), repo) == [f"Update {where.script}"]  # only the rules differ
    left = f"Left {where.script} alone: it isn't as this version of repofiles writes it. To {{}} it and keep a copy: repofiles apply --force"
    for force, said in [("replace", f"Replace {where.script}, keeping yours in "), ("remove", f"Remove {where.script}, keeping yours in ")]:
        script.write_text(script.read_text("utf-8").replace("return 2", f"return 0  # so that I can {force} it"), encoding="utf-8", newline="\n")
        changed, p = script.read_bytes(), profile_for(profile_of, program, write="true" if force == "replace" else "false")
        assert do(p, repo)[0] == left.format(force) and script.read_bytes() == changed and found(p, repo, program).state == "fail"
        assert do(p, repo, force=True)[0].startswith(said) and changed in [copy.read_bytes() for copy in kept.rglob("*" + gateway.SCRIPT)]
        assert not script.exists() if force == "remove" else gateway.unchanged(script.read_text("utf-8"))


@EACH
def test_nothing_is_written_until_a_profile_switches_it_on(put, profile_of, program):
    repo = put({"README.md": "# Project\n"})
    quiet = profile_of(f'[agents]\nkeep_out = ["LICENSE"]\n[agents.hooks.{program}]\ndeny_tools = ["Bash"]')
    assert do(quiet, repo) == [] and found(quiet, repo, program) is None
    empty = profile_of(f"[agents.hooks.{program}]\nwrite = true")
    with pytest.raises(Mistake, match="before writing its hook"):
        Setup(empty, repo).steps()
    assert found(empty, repo, program).state == "fail"
    with pytest.raises(Mistake, match="repo-relative paths in agents.keep_out"):
        Setup(profile_of(f'[agents]\nkeep_out = ["../x"]\n[agents.hooks.{program}]\nwrite = true'), repo).steps()
    assert do(profile_of(f"[agents.hooks.{program}]\nwrite = false"), repo) == []


@EACH
def test_a_starter_file_cannot_take_the_gateways_place(put, profile_of, program):
    repo, where = put({"README.md": "# Project\n"}), gateway.PROGRAMS[program]
    text = f'[agents]\nkeep_out = ["LICENSE"]\n[agents.hooks.{program}]\nwrite = true\n[files.copy]\n"{where.file}" = "mine"'
    with pytest.raises(Mistake, match="for itself"):
        Setup(profile_of(text, files={"files/mine": "{}\n"}), repo).steps()


@pytest.mark.skipif(os.name == "nt", reason="Windows symlinks may require additional privileges")
@EACH
def test_it_never_writes_behind_a_link(put, profile_of, tmp_path, program):
    repo, where = put({"README.md": "# Project\n"}), gateway.PROGRAMS[program]
    (tmp_path / "elsewhere").mkdir()
    (repo.root / where.file.split("/")[0]).symlink_to(tmp_path / "elsewhere")
    with pytest.raises(Mistake, match="link"):
        Setup(profile_for(profile_of, program), repo).steps()
    assert do(profile_for(profile_of, program, write="false"), repo) == [] and not list((tmp_path / "elsewhere").iterdir())


def test_the_copilot_files_are_those_of_0_3_0(profile_of):
    """Copilot's two files must not change by a byte, whatever else a profile switches on."""
    text = '[agents]\nkeep_out = [".github/workflows/", "LICENSE", "*.lock"]\nafter_edit = ["python-syntax", "trailing-whitespace"]\n'
    text += '\n[agents.hooks.copilot]\nwrite = true\ndeny_tools = ["bash", "apply_patch"]\n'
    alone = copilot_files(profile_of(text, "alone"))
    together = copilot_files(profile_of(text + "".join(f'\n[agents.hooks.{program}]\nwrite = true\ndeny_tools = ["Bash"]\n' for program in gateway.PROGRAMS), "together"))
    assert together == alone and {name: hashlib.sha256(body.encode()).hexdigest() for name, body in alone.items()} == AS_IN_0_3_0


def test_diff_shows_what_apply_would_do(put, profile_of, folder, capsys):
    put({"README.md": "# Project\n", ".gemini/settings.json": b'{"theme": "theirs",}\n'})
    profile_of('[agents]\nkeep_out = ["LICENSE"]\n' + "".join(f"\n[agents.hooks.{program}]\nwrite = true\n" for program in gateway.PROGRAMS))
    assert main(["use", "mine", "--repo", str(folder)]) == 0
    capsys.readouterr()
    assert main(["diff", "--repo", str(folder)]) == 0
    out = capsys.readouterr().out
    assert all(f"  Add {where.script}\n" in out for where in gateway.PROGRAMS.values()) and "  Add .claude/settings.json\n" in out and "  Add .codex/hooks.json\n" in out
    assert "- Left .gemini/settings.json alone: it isn't plain JSON, at line 1, column " in out and '"name": "repofiles-gateway"' in out and "5 to do" in out
    assert not (folder / ".claude").exists() and not (folder / ".codex").exists() and not (folder / ".gemini" / "hooks").exists()
    assert main(["apply", "--repo", str(folder)]) == 0 and (folder / ".gemini" / "settings.json").read_bytes() == b'{"theme": "theirs",}\n'
    (folder / ".gemini" / "settings.json").write_bytes(b'{"theme": "theirs"}\n')
    assert main(["apply", "--repo", str(folder)]) == 0 and "Add the repofiles gateway to .gemini/settings.json" in capsys.readouterr().out
    git(folder, "add", "-A")
    assert main(["check", "--repo", str(folder), "--json"]) == 0
    states = {r["name"]: r["state"] for r in json.loads(capsys.readouterr().out)}
    assert all(states[f"agents.hooks.{program}"] == "ok" for program in gateway.PROGRAMS) and "agents.hooks.copilot" not in states
