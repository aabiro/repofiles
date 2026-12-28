"""The repofiles gateway for Claude Code, Codex and Gemini CLI.

First what can ask for approval and what is always refused. Then its one entry in a JSON file the repo's owner may already have.
Last, what `apply` and `check` make of both in a repo.
The tool calls here are made up from the vendors' documentation. None of the three programs was run.
"""

import ast
import hashlib
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import git

from repofiles import agent_request, approval_hook, gateway, passkey
from repofiles.apply import COPILOT_CONFIG, COPILOT_SCRIPT, Setup, copilot_files
from repofiles.check import Result, check
from repofiles.cli import main
from repofiles.profile import Profile, pack, unpack
from repofiles.repo import Repo
from repofiles.schema import PROGRAMS, Mistake

KEEP_OUT = ["LICENSE", ".github/workflows/", "*.lock", "docs/private/*.md", "straße.md"]
SECRET = "do-not-repeat-this"  # stands for what an agent writes: the gateway must never print it
ASK, PATH, TOOL, BLOCK = "requires approval", "agents.keep_out", "deny_tools", "refused"

# A tool the profile denies, the shell, and a tool that only reads, as each program calls them.
WORDS = {
    "copilot": {"denied": "bash"},
    "claude": {"denied": "WebFetch", "shell": "Bash", "read": "Read"},
    "codex": {"denied": "update_plan", "shell": "Bash", "read": "mcp__fs__read"},
    "gemini": {"denied": "google_web_search", "shell": "run_shell_command", "read": "read_file"},
}

# One table for every program: what an agent tries, and what the gateway says to it. A path is seen from the top of the repo.
TABLE = [
    ("edit", "src/main.py", ASK),
    ("edit", "docs/new/page.md", ASK),  # in a folder that is not there yet
    ("edit", "LICENSE", PATH),
    ("edit", "license", PATH),  # capital letters do not count
    ("edit", "src/../LICENSE", PATH),
    ("edit", ".github/workflows/deploy.yml", PATH),
    ("edit", "vendor/pkg/deps.lock", PATH),
    ("edit", "docs/private/plan.md", PATH),
    ("edit", "docs/public/plan.md", ASK),
    ("edit", "Straße.md", PATH),
    ("edit", "LICENSE.txt", ASK),
    ("edit", "../elsewhere/notes.txt", BLOCK),  # outside the repo
    ("edit", "../elsewhere/LICENSE", BLOCK),  # outside the repo, even under a protected name
    ("denied", "", TOOL),
    ("nearly denied", "", BLOCK),  # other unknown tools cannot ask either
    ("unknown", "LICENSE", BLOCK),  # a tool the script has never heard of, such as another program's
    ("shell", "rm LICENSE", BLOCK),  # shell tools are refused
    ("read", "LICENSE", BLOCK),
    ("nameless", "LICENSE", BLOCK),  # a file tool whose call names no file the script can read
    ("patch", "*** Update File: src/main.py\n@@\n-a\n+b\n*** Update File: LICENSE\n@@\n-a\n+b", PATH),  # one ordinary and one protected file
    ("patch", "*** Update File: src/main.py\n*** Move to: .github/workflows/ci.yml\n@@\n-a\n+b", PATH),  # a move into a protected path
    ("patch", "*** Update File: deps.lock\n*** Move to: deps.txt\n@@\n-a\n+b", PATH),  # and a move out of one
    ("patch", "*** Add File: a.txt\n+a\n*** Update File: src/main.py\n@@\n-a\n+b\n*** Delete File: old.txt", ASK),
    ("patch", "*** Environment ID: one\n*** Add File: a.txt\n+a", BLOCK),  # a line that names no file
    ("patch", "  *** Delete File: LICENSE  ", PATH),  # Codex reads past spaces around a marker
    ("patch", "*** Update File: notes.md\n@@\n-a\n+*** Update File: LICENSE", ASK),  # text of the file, not a line of the patch
    ("raw", b"", BLOCK),
    ("raw", b"not JSON, and " + SECRET.encode(), BLOCK),
    ("raw", b"[1, 2]", BLOCK),
    ("raw", b"{}", BLOCK),
    ("raw", b'{"tool_name": 7, "tool_input": {"file_path": "LICENSE"}}', BLOCK),
    ("raw", b"\xff\xfe\x00", BLOCK),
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
    full = (root / what).as_posix()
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
    """An eligible action can reach review. Every case must still stop without approval."""
    code, out, err = ask(root, program, said, cwd)
    assert (code, out, err) == (2, b"", (approval_hook.WHY + "\n").encode()), said
    assert SECRET.encode() not in err and b"Traceback" not in err
    hook = {"write": True, "deny_tools": [WORDS[program]["denied"]]}
    p = Profile(["test"], {"agents.hooks": {program: hook}, "agents.keep_out": KEEP_OUT, "arbiter": passkey.METHOD})
    repo = Repo(root)

    def describe() -> dict:
        message = passkey.unique(said)
        if cwd is not None:
            message.setdefault("cwd", str(cwd))
        return agent_request.describe(program, message, repo, p)

    if verdict == ASK:
        assert describe()["files"]
    else:
        with pytest.raises((Mistake, ValueError)):
            describe()


def gateway_in(root: Path, program: str) -> Path:
    """A project with a pinned script and no enrollment or listener."""
    path = root / gateway.PROGRAMS[program].script
    path.parent.mkdir(parents=True)
    git(root, "init", "-q")
    for name in ("src", "docs"):
        (root / name).mkdir()
    path.write_text(gateway.guarded(program, "a" * 64), encoding="utf-8", newline="\n")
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
        (root / "src", "private/plan.md", ASK),
        (root.parent, "LICENSE", BLOCK),
        (root.parent, "repo/LICENSE", PATH),
    ]:
        for tool, args in spellings(program, Path(""), "edit", what)[:2]:
            judged(root, program, event(program, root, tool, args, cwd=str(cwd)), verdict)
    tool, args = spellings(program, Path(""), "edit", "LICENSE")[0]
    said = json.loads(event(program, root, tool, args))
    del said["cwd"]  # no working folder is said, so it is the one the script runs in
    judged(root, program, json.dumps(said).encode(), PATH, cwd=root)
    judged(root, program, json.dumps(said).encode(), BLOCK, cwd=root.parent)


def test_the_folders_above_the_repo_may_be_spelled_otherwise(repos):
    """On macOS and Windows capital letters do not tell two folders apart. The script cannot know, so it never counts them."""
    root = repos["claude"]
    loud = Path(str(root).upper())
    for tool, args in spellings("claude", loud, "edit", "LICENSE"):
        judged(root, "claude", event("claude", root, tool, args), PATH)
    judged(root, "claude", event("claude", root, "Write", {"file_path": root.as_posix() + "/LICENSE", "content": SECRET}), PATH)
    judged(root, "claude", event("claude", root, "Write", {"file_path": str(root) + os.sep, "content": SECRET}), BLOCK)  # the top itself is no file


@pytest.mark.skipif(os.name == "nt", reason="Windows symlinks may require additional privileges")
@pytest.mark.parametrize("program", list(gateway.PROGRAMS))
def test_links_cannot_be_approved(tmp_path, program):
    root, door = gateway_in(tmp_path / "real" / "repo", program), tmp_path / "door" / "repo"
    (tmp_path / "door").symlink_to(tmp_path / "real")
    (root / "LICENSE").write_text("original\n")
    (root / "alias").symlink_to("LICENSE")
    (root / ".github").mkdir()
    (root / "shortcut").symlink_to(root / ".github")
    (root / "away").symlink_to(tmp_path)
    for seen, what, verdict in [(root, "alias", PATH), (root, "shortcut/workflows/ci.yml", PATH), (root, "away/notes.txt", BLOCK), (door, "LICENSE", PATH), (door, "src/main.py", BLOCK)]:
        for tool, args in spellings(program, seen, "edit", what)[:2]:
            judged(root, program, event(program, seen, tool, args), verdict)
    tool, args = spellings(program, root, "edit", "LICENSE")[0]
    judged(door, program, event(program, root, tool, args), PATH)  # the script itself is reached through a link, and the file is not


def test_a_refusal_discloses_no_input(repos):
    root = repos["claude"]
    said = event("claude", root, "Write", {"file_path": str(root / ".github" / "workflows" / "private-name.yml"), "content": SECRET}, user_email="robin@example.com")
    expected = (2, b"", (approval_hook.WHY + "\n").encode())
    assert ask(root, "claude", said) == expected
    assert ask(root, "claude", event("claude", root, "WebFetch", {"url": "https://example.com/" + SECRET})) == expected


@pytest.mark.parametrize("program", list(gateway.PROGRAMS))
def test_pinned_script_is_ascii_and_recognition_is_exact(program):
    path = gateway.PROGRAMS[program].script
    text = gateway.guarded(program, "f" * 64)
    assert text.isascii() and text.endswith("\n") and "\r" not in text
    rules = {line.targets[0].id: line.value for line in ast.parse(text, feature_version=(3, 9)).body if isinstance(line, ast.Assign)}
    assert [ast.literal_eval(rules[name]) for name in ("PROGRAM", "RULES_SHA256")] == [program, "f" * 64]
    assert gateway.unchanged(text, path)
    assert not gateway.unchanged(text, "unrelated")
    for other in (text + "import this\n", text.replace("return 2", "return 0"), text.replace("f" * 64, "0"), text.replace("RULES_SHA256 = ", "RULES_SHA256 = other or ")):
        assert not gateway.unchanged(other, path)


@pytest.mark.skipif(os.name == "nt", reason="closing a stream before a program starts is done differently on Windows")
def test_a_refusal_stands_when_nobody_listens(repos):
    """With stderr closed the sentence is lost. The exit code is what refuses, so it must not change."""
    root = repos["gemini"]
    said = event("gemini", root, "write_file", {"file_path": "LICENSE", "content": SECRET})
    for closed in (1, 2):
        result = subprocess.run([sys.executable, "-I", str(root / gateway.PROGRAMS["gemini"].script)], input=said, cwd=root, preexec_fn=lambda fd=closed: os.close(fd))
        assert result.returncode == 2


@pytest.mark.parametrize("program", PROGRAMS)
def test_keep_out_is_the_same_for_every_client(program, put, profile_of):
    from test_arbiter import file_event

    repo = put({"LICENSE": "fixture\n"})
    p = profile_for(profile_of, program, keep_out=json.dumps(KEEP_OUT))
    for path in ("a/fixture.lock", "LICENSE", "private/LICENSE", "Straße.md"):
        with pytest.raises(Mistake):
            agent_request.describe(program, file_event(program, repo.root, path), repo, p)


def test_a_script_that_is_gone_refuses_every_call(tmp_path):
    """Python itself ends with code 2 when it can't open a script, and code 2 is what refuses. The docs warn about it."""
    result = subprocess.run([sys.executable, "-I", str(tmp_path / "hooks" / gateway.SCRIPT)], input=b"{}", capture_output=True)
    assert result.returncode == 2 and not result.stdout


@pytest.mark.skipif(os.name == "nt", reason="the entry is a line for a POSIX shell")
def test_claudes_entry_finds_the_script_without_its_variable(tmp_path, monkeypatch):
    """Other programs run the entry in `.claude/settings.json` too, and not all of them are known to set CLAUDE_PROJECT_DIR.
    If the script were not found then, every call would be refused. So the entry asks Git where the top of the repo is."""
    root = gateway_in(tmp_path / "repo", "claude")
    (root / "deep" / "down").mkdir(parents=True)
    command = gateway.PROGRAMS["claude"].command.replace("python3", shlex.quote(sys.executable), 1)
    protected, plain = (event("claude", root, "Write", {"file_path": str(root / name)}) for name in ("LICENSE", "notes.txt"))

    def run(said: bytes, cwd: Path) -> int:
        result = subprocess.run(["sh", "-c", command], input=said, capture_output=True, cwd=cwd)
        assert result.stderr.decode().strip() == approval_hook.WHY  # A missing file also gives 2.
        return result.returncode

    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    assert [run(protected, root), run(plain, root), run(protected, root / "deep" / "down")] == [2, 2, 2]  # found through Git, from any folder of the repo
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(root))
    assert [run(protected, tmp_path), run(plain, tmp_path)] == [2, 2]  # found through the variable, as Claude Code sets it


# The gateway's one entry, in a JSON file that the repo's owner may already have.

EACH = pytest.mark.parametrize("program", list(gateway.PROGRAMS))


def theirs(program: str) -> dict:
    """A file as an owner might keep it: keys before and after `hooks`, hooks of their own, and a letter that is not ASCII."""
    mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": "./mine.sh", "statusMessage": "Prüfe"}]}
    hooks = {"Stop": [{"hooks": [{"type": "command", "command": "./done.sh"}]}], gateway.PROGRAMS[program].event: [mine], "disabled": ["an-old-hook"]}
    if program == "codex":
        return {"description": "Owner settings", "hooks": hooks}
    return {"$schema": "https://example.com/settings.json", "permissions": {"allow": ["Bash(npm test)"], "deny": []}, "hooks": hooks, "model": "one-of-theirs"}


def as_written(data: dict, indent: int = 2) -> bytes:
    return (json.dumps(data, indent=indent, ensure_ascii=False) + "\n").encode()


def test_the_entries_are_as_the_vendors_document_them():
    claude = {
        "type": "command",
        "command": 'root=$(git -C "${CLAUDE_PROJECT_DIR:-.}" rev-parse --show-toplevel) && python3 -I "$root/.claude/hooks/repofiles_gateway.py" || exit 2',
        "timeout": 150,
        "onFailure": "block",
    }
    assert json.loads(gateway.by_hand("claude")) == {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [claude]}]}}
    codex = {"type": "command", "command": 'root=$(git rev-parse --show-toplevel) && python3 -I "$root/.codex/hooks/repofiles_gateway.py" || exit 2', "timeout": 150, "onFailure": "block"}
    assert json.loads(gateway.by_hand("codex")) == {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [codex]}]}}
    gemini = {"name": "repofiles-gateway", "type": "command", "command": 'root=$(git rev-parse --show-toplevel) && python3 -I "$root/.gemini/hooks/repofiles_gateway.py" || exit 2', "timeout": 150000}
    assert json.loads(gateway.by_hand("gemini")) == {"hooks": {"BeforeTool": [{"matcher": "*", "hooks": [gemini]}]}}
    assert [gateway.PROGRAMS[program].script for program in gateway.PROGRAMS] == [".claude/hooks/repofiles_gateway.py", ".codex/hooks/repofiles_gateway.py", ".gemini/hooks/repofiles_gateway.py"]


@EACH
def test_the_entry_goes_in_and_nothing_else_changes(program):
    """The owner's file keeps its own four spaces and every letter of it. A second time changes nothing."""
    before, alone, event = as_written(theirs(program), indent=4).decode(), gateway.by_hand(program), gateway.PROGRAMS[program].event
    with_it = gateway.registered(before, program)
    expected = theirs(program)
    expected["hooks"][event].append(gateway.entry(program))
    assert with_it == as_written(expected, indent=4).decode()  # the entry stands in the owner's own four spaces
    assert gateway.registered(with_it, program) == with_it and gateway.holds(with_it, program) and not gateway.holds(before, program)
    assert gateway.registered(None, program) == alone == gateway.registered("{}\n", program) and not gateway.holds(None, program)


LAYOUTS = {
    "four spaces": lambda data: json.dumps(data, indent=4, ensure_ascii=False) + "\n",
    "tabs": lambda data: json.dumps(data, indent="\t", ensure_ascii=False) + "\n",
    "Windows line ends": lambda data: (json.dumps(data, indent=2, ensure_ascii=False) + "\n").replace("\n", "\r\n"),
    "no line end at the end": lambda data: json.dumps(data, indent=2, ensure_ascii=False),
    "short lists on one line": lambda data: json.dumps(data, indent=2, ensure_ascii=False).replace('[\n      "Bash(npm test)"\n    ]', '["Bash(npm test)"]') + "\n",
    "all on one line": lambda data: json.dumps(data, ensure_ascii=False) + "\n",
    "no spaces at all": lambda data: json.dumps(data, ensure_ascii=False, separators=(",", ":")),
}
# Files in which the entry has no list to join yet, or no neighbour to stand beside.
BARE = [
    '{\n  "model": "theirs"\n}\n',
    '{\n  "hooks": {\n    "Stop": []\n  }\n}\n',
    '{\n  "model": "m",\n  "hooks": {}\n}\n',
    '{\n  "hooks": {\n    "EVENT": []\n  }\n}\n',
    "{}\n",
    "{ }\n",
    '{"model": "theirs", "permissions": {"allow": ["x"]}}\n',
    '{"hooks": {"EVENT": []}}',
]


@EACH
@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_owners_layout_stays_letter_for_letter(program, layout):
    """The entry is put into the file where it belongs. Every other letter of the owner's stays where it was."""
    before = LAYOUTS[layout](theirs(program))
    with_it = gateway.registered(before, program)
    assert json.loads(with_it)["hooks"][gateway.PROGRAMS[program].event][-1] == gateway.entry(program)
    start = next(i for i in range(len(before)) if before[i] != with_it[i])
    assert with_it.endswith(before[start:]) and len(with_it) > len(before)  # the owner's text, with one piece put in
    assert with_it.count("\n") == before.count("\n") or "\n" in before.strip()  # a file on one line stays on one line
    assert gateway.registered(with_it, program) == with_it


@EACH
@pytest.mark.parametrize("bare", BARE)
def test_the_entry_finds_its_place_in_any_file(program, bare):
    """No hooks yet, hooks without this event, an empty list, nothing at all, a file on one line: the entry goes in,
    and what was there stays as it was written."""
    event = gateway.PROGRAMS[program].event
    before = bare.replace("EVENT", event)
    if program == "codex" and "model" in before:
        with pytest.raises(Mistake, match="top level"):
            gateway.registered(before, program)
        before = before.replace('"model"', '"description"').replace(', "permissions": {"allow": ["x"]}', "")
    with_it = gateway.registered(before, program)
    was = json.loads(before)
    hooks = was.get("hooks", {})
    assert json.dumps(json.loads(with_it)) == json.dumps({**was, "hooks": {**hooks, event: [*hooks.get(event, []), gateway.entry(program)]}})
    rest = iter(with_it)
    assert all(letter in rest for letter in before if not letter.isspace())  # every letter of the owner's, in its order
    assert gateway.registered(with_it, program) == with_it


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
    """No new text comes back, only what is in the way. And nobody says whether the gateway is in such a file."""
    for ask in (gateway.registered, gateway.holds):
        with pytest.raises(Mistake, match=why):
            ask(text.replace("EVENT", gateway.PROGRAMS[program].event), program)


def test_what_the_owner_wrote_is_not_written_again():
    """A number too large for Python to hold, half a pair of surrogates: such things stay as the owner wrote them,
    because the file is never written again as a whole."""
    assert gateway.registered('{"limit": 1e999}', "claude").startswith('{"limit": 1e999, "hooks": {')
    half = gateway.registered('{"note": "caf\\u00e9 \\ud83d"}', "claude")
    assert half.startswith('{"note": "caf\\u00e9 \\ud83d", "hooks": {') and half.isascii()


# What apply and check make of the script and the entry in a repo.

AS_IN_0_3_0 = {
    ".github/hooks/repofiles.py": "3ef6262c9f5c9cd7f098c20d273a1aa03dd04fbd9c5b3181bdc7504ecdd9a153",
    ".github/hooks/repofiles.json": "7ca7b21ba56bc7bba8bfe6ba165bb8373380f8a24f4162c85733adb5816a1edd",
}


def profile_for(profile_of, program: str, write: str = "true", keep_out: str = '["LICENSE", ".github/workflows/"]') -> Profile:
    return profile_of(f'arbiter = {{ method = "webauthn" }}\n[agents]\nkeep_out = {keep_out}\n\n[agents.hooks.{program}]\nwrite = {write}\ndeny_tools = ["{WORDS[program]["denied"]}"]\n')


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
    assert (repo.root / where.script).read_bytes() == gateway.guarded(program, p.fingerprint).encode()
    assert do(p, repo) == []  # twice changes nothing
    assert found(p, repo, program).state == "fail"  # new files still need staging
    repo.git("add", "-A")
    assert found(p, repo, program).state == "ok"
    saved = tmp_path / "pack.json"
    saved.write_text(pack(p), encoding="utf-8")
    assert found(unpack(saved), repo, program).state == "ok"  # a build server reads the same from a pack
    assert found(profile_for(profile_of, program, keep_out='["other/"]'), repo, program).state == "fail"
    for kind, what, verdict in [("edit", "LICENSE", PATH), ("edit", "src/main.py", ASK), ("denied", "", TOOL)]:  # and the script it wrote judges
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
    assert written == as_written(after, indent=4) and "Prüfe".encode() in written  # their own four spaces, and their letters as they wrote them
    assert os.name == "nt" or file.stat().st_mode & 0o777 == 0o600  # and it is no more open to others than it was
    assert [kept.read_bytes() for kept in (repo.common / "repofiles" / "before").rglob(where.file.replace("/", "__"))] == [as_written(before, indent=4)]
    assert do(p, repo) == [] and file.read_bytes() == written
    file.write_bytes(as_written(after))  # the owner lays the file out another way: nothing in it has to change
    assert do(p, repo) == [] and file.read_bytes() == as_written(after)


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
    said = found(off, repo, program)
    assert (said.state, said.said, said.fixable) == ("fail", gateway.off(where.title, [where.script]), False)  # the script is there, and only a person takes it out
    named = mine + where.script.encode()  # the file names the script somewhere, and still can't be read
    (repo.root / where.file).write_bytes(named)
    both = gateway.off(where.title, [where.script, f"the entry that names {gateway.SCRIPT} in {where.file}"])
    assert found(off, repo, program).said == both and do(off, repo) == [both]
    assert (repo.root / where.file).read_bytes() == named and (repo.root / where.script).is_file()  # apply took nothing away


@EACH
def test_an_entry_of_its_own_is_put_right_where_it_stands(put, profile_of, program):
    where = gateway.PROGRAMS[program]
    one, two = ({"matcher": name, "hooks": [{"type": "command", "command": f"./{name}.sh"}]} for name in ("one", "two"))
    old = {"matcher": "Edit|Write", "hooks": [{"type": "command", "command": f"python3 {where.script}", "timeout": 5}]}
    repo = put({where.file: as_written({"hooks": {where.event: [one, old, two]}}, indent=4)})
    p = profile_for(profile_of, program)
    assert do(p, repo) == [f"Add {where.script}", f"Update the repofiles gateway in {where.file}"]
    assert (repo.root / where.file).read_bytes() == as_written({"hooks": {where.event: [one, gateway.entry(program), two]}}, indent=4)
    assert do(p, repo) == []


@EACH
@pytest.mark.parametrize("case", ["beside a command of the owner's", "in two entries"])
def test_a_command_of_its_own_in_two_places_is_left_for_a_person(put, profile_of, program, case):
    """repofiles can't know which the owner meant. So it changes nothing, says so, and `check` says no."""
    where = gateway.PROGRAMS[program]
    beside = {"matcher": "three", "hooks": [{"type": "command", "command": f"sh ./{gateway.SCRIPT}"}, {"type": "command", "command": "./three.sh"}]}
    mine = as_written({"hooks": {where.event: [beside] if case.startswith("beside") else [gateway.entry(program), gateway.entry(program)]}})
    repo = put({where.file: mine})
    p = profile_for(profile_of, program)
    script, left = Setup(p, repo).steps()
    assert script.said == f"Add {where.script}" and left.do is None
    assert left.said.startswith(f"Left {where.file} alone: it names {gateway.SCRIPT} more than once, or beside a command of your own")
    do(p, repo)
    repo.git("add", "-A")
    assert (repo.root / where.file).read_bytes() == mine and found(p, repo, program).state == "fail"


@EACH
def test_switched_off_nothing_is_taken_away(put, profile_of, program):
    """`write = false` says that the gateway must be gone. `check` says no until it is, `apply` says what is still there,
    and a person takes it out."""
    where, before = gateway.PROGRAMS[program], as_written(theirs(program), indent=4)
    repo = put({where.file: before})
    do(profile_for(profile_of, program), repo)
    repo.git("add", "-A")
    script, with_it = (repo.root / where.script).read_bytes(), (repo.root / where.file).read_bytes()
    off, entered = profile_for(profile_of, program, write="false"), f"the entry that names {gateway.SCRIPT} in {where.file}"
    still = gateway.off(where.title, [where.script, entered])
    said = found(off, repo, program)
    assert (said.state, said.said, said.fixable) == ("fail", still, False)
    assert do(off, repo) == [still] and do(off, repo, force=True) == [still]
    assert (repo.root / where.script).read_bytes() == script and (repo.root / where.file).read_bytes() == with_it  # not a letter is gone
    (repo.root / where.script).unlink()  # the person takes the script out
    assert found(off, repo, program).said == gateway.off(where.title, [entered])
    (repo.root / where.file).write_bytes(before)  # and the entry
    assert found(off, repo, program).state == "ok" and do(off, repo) == []  # now the answer is yes: it is gone


@EACH
def test_a_copy_that_is_kept_is_never_written_over(put, profile_of, program, monkeypatch):
    """The folder of kept copies is named by the second. Two runs within one second must each keep their copy."""
    repo, where = put({"README.md": "# Project\n"}), gateway.PROGRAMS[program]
    monkeypatch.setattr("repofiles.apply.time.strftime", lambda *_: "2026-12-27-140802")
    texts = []
    for keep_out in ('["LICENSE"]', '["LICENSE", "one/"]', '["LICENSE", "two/"]'):
        do(profile_for(profile_of, program, keep_out=keep_out), repo)
        texts.append((repo.root / where.script).read_bytes())
    before, name = repo.common / "repofiles" / "before", where.script.replace("/", "__")
    assert (before / "2026-12-27-140802" / name).read_bytes() == texts[0] and (before / "2026-12-27-140802-2" / name).read_bytes() == texts[1]


@EACH
def test_switched_off_a_file_it_made_stays_too(put, profile_of, program):
    repo, where = put({"README.md": "# Project\n"}), gateway.PROGRAMS[program]
    do(profile_for(profile_of, program), repo)
    off = profile_for(profile_of, program, write="false")
    assert len(do(off, repo)) == 1 and found(off, repo, program).state == "fail"
    assert (repo.root / where.file).read_bytes() == gateway.by_hand(program).encode() and (repo.root / where.script).is_file()


@EACH
@pytest.mark.parametrize("mine", [b"{}\n", b'{\r\n    "model": "theirs"\r\n}\r\n'])
def test_an_owners_file_keeps_its_line_ends_and_is_never_taken_away(put, profile_of, program, mine):
    where = gateway.PROGRAMS[program]
    if program == "codex":
        mine = mine.replace(b'"model"', b'"description"')
    repo = put({where.file: mine})
    assert do(profile_for(profile_of, program), repo) == [f"Add {where.script}", f"Add the repofiles gateway to {where.file}"]
    with_it = (repo.root / where.file).read_bytes()
    assert with_it.count(b"\r\n") == (with_it.count(b"\n") if b"\r\n" in mine else 0)  # the owner's line ends, in every line
    assert [kept.read_bytes() for kept in (repo.common / "repofiles" / "before").rglob(where.file.replace("/", "__"))] == [mine]
    do(profile_for(profile_of, program, write="false"), repo)
    assert (repo.root / where.file).read_bytes() == with_it


@EACH
def test_a_script_somebody_changed_by_hand_is_left_alone(put, profile_of, program):
    repo, where = put({"README.md": "# Project\n"}), gateway.PROGRAMS[program]
    do(profile_for(profile_of, program), repo)
    script, book, kept = repo.root / where.script, repo.common / "repofiles" / "written.json", repo.common / "repofiles" / "before"
    book.unlink()  # as in a teammate's clone, which never wrote the script itself
    assert do(profile_for(profile_of, program, keep_out='["LICENSE", "private/"]'), repo) == [f"Update {where.script}"]  # only the rules differ
    script.write_text(script.read_text("utf-8").replace("return 2", "return 0  # so that I can go on"), encoding="utf-8", newline="\n")
    changed, p = script.read_bytes(), profile_for(profile_of, program)
    assert do(p, repo)[0] == f"Left {where.script} alone: it isn't as this version of repofiles writes it. To replace it and keep a copy: repofiles apply --force"
    assert script.read_bytes() == changed and found(p, repo, program).state == "fail"
    assert do(p, repo, force=True)[0].startswith(f"Replace {where.script}, keeping yours in ") and changed in [copy.read_bytes() for copy in kept.rglob("*" + gateway.SCRIPT)]
    assert gateway.unchanged(script.read_text("utf-8"), where.script)


@EACH
def test_nothing_is_written_until_a_profile_switches_it_on(put, profile_of, program):
    repo = put({"README.md": "# Project\n"})
    quiet = profile_of(f'[agents]\nkeep_out = ["LICENSE"]\n[agents.hooks.{program}]\ndeny_tools = ["Bash"]')
    assert do(quiet, repo) == [] and found(quiet, repo, program) is None
    empty = profile_of(f"[agents.hooks.{program}]\nwrite = true")
    with pytest.raises(Mistake, match="webauthn"):
        Setup(empty, repo).steps()
    assert found(empty, repo, program).state == "fail"
    with pytest.raises(Mistake, match="repo-relative paths in agents.keep_out"):
        Setup(profile_of(f'arbiter = {{ method = "webauthn" }}\n[agents]\nkeep_out = ["../x"]\n[agents.hooks.{program}]\nwrite = true'), repo).steps()
    assert do(profile_of(f"[agents.hooks.{program}]\nwrite = false"), repo) == []


@EACH
def test_a_starter_file_cannot_take_the_gateways_place(put, profile_of, program):
    repo, where = put({"README.md": "# Project\n"}), gateway.PROGRAMS[program]
    text = f'arbiter = {{ method = "webauthn" }}\n[agents]\nkeep_out = ["LICENSE"]\n[agents.hooks.{program}]\nwrite = true\n[files.copy]\n"{where.file}" = "mine"'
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


def test_older_copilot_files_are_not_approval_gateways(profile_of):
    text = '[agents]\nkeep_out = [".github/workflows/", "LICENSE", "*.lock"]\nafter_edit = ["python-syntax", "trailing-whitespace"]\n'
    text += '\n[agents.hooks.copilot]\nwrite = true\ndeny_tools = ["bash", "apply_patch"]\n'
    with pytest.raises(Mistake, match="webauthn"):
        copilot_files(profile_of(text))
    text = 'arbiter = { method = "webauthn" }\n' + text
    alone = copilot_files(profile_of(text, "alone"))
    together = copilot_files(profile_of(text + "".join(f'\n[agents.hooks.{program}]\nwrite = true\ndeny_tools = ["Bash"]\n' for program in gateway.PROGRAMS), "together"))
    assert together[COPILOT_CONFIG] == alone[COPILOT_CONFIG] and together[COPILOT_SCRIPT] != alone[COPILOT_SCRIPT]
    assert all(hashlib.sha256(body.encode()).hexdigest() != AS_IN_0_3_0[name] for name, body in alone.items())


@pytest.mark.parametrize(
    "invalid",
    [{"model": "owner"}, {"$schema": "owner"}, {"description": 1}, {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "true", "onFailure": "invalid"}]}]}}],
)
def test_codex_parser_conflicts_stop_the_whole_plan(put, profile_of, invalid, capsys):
    where = gateway.PROGRAMS["codex"]
    original = as_written(invalid)
    repo = put({where.file: original})
    p = profile_for(profile_of, "codex")
    args = ["--repo", str(repo.root)]
    assert main(["use", "mine", *args]) == 0
    assert main(["diff", *args]) == 0
    assert f"Left {where.file} alone" in capsys.readouterr().out
    assert main(["apply", "--force", *args]) == 2
    assert main(["doctor", *args]) == 1
    assert "FAIL  codex:" in capsys.readouterr().out
    assert found(p, repo, "codex").state == "fail"
    assert (repo.root / where.file).read_bytes() == original
    assert not (repo.root / where.script).exists()


def test_diff_shows_what_apply_would_do(put, profile_of, folder, capsys):
    repo = put({"README.md": "# Project\n", ".gemini/settings.json": b'{"theme": "theirs",}\n'})
    p = profile_of('arbiter = { method = "webauthn" }\n[agents]\nkeep_out = ["LICENSE"]\n' + "".join(f"\n[agents.hooks.{program}]\nwrite = true\n" for program in gateway.PROGRAMS))
    assert main(["use", "mine", "--repo", str(folder)]) == 0
    capsys.readouterr()
    assert main(["diff", "--repo", str(folder)]) == 0
    out = capsys.readouterr().out
    assert all(f"  Add {where.script}\n" in out for where in gateway.PROGRAMS.values()) and "  Add .claude/settings.json\n" in out and "  Add .codex/hooks.json\n" in out
    assert "- Left .gemini/settings.json alone: it isn't plain JSON, at line 1, column " in out and '"name": "repofiles-gateway"' in out and "5 to do" in out
    assert not (folder / ".claude").exists() and not (folder / ".codex").exists() and not (folder / ".gemini" / "hooks").exists()
    assert main(["apply", "--repo", str(folder)]) == 2 and (folder / ".gemini" / "settings.json").read_bytes() == b'{"theme": "theirs",}\n'
    (folder / ".gemini" / "settings.json").write_bytes(b'{"theme": "theirs"}\n')
    assert main(["apply", "--repo", str(folder)]) == 2
    assert not (folder / ".claude").exists() and not (folder / ".codex").exists() and not (folder / ".gemini" / "hooks").exists()
    assert "Add the repofiles gateway to .gemini/settings.json" in do(p, repo)
    capsys.readouterr()
    git(folder, "add", "-A")
    assert main(["check", "--repo", str(folder), "--json"]) == 0
    states = {r["name"]: r["state"] for r in json.loads(capsys.readouterr().out)}
    assert all(states[f"agents.hooks.{program}"] == "ok" for program in gateway.PROGRAMS) and "agents.hooks.copilot" not in states
