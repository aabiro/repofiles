"""The repofiles gateway for the agent programs that keep their hooks in a JSON file the repo's owner may already have.

For each program there is a script that judges a tool call, and one entry in the program's file that makes it ask the script.
Nothing here writes a file: `apply.py` does that, and `check.py` compares.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from repofiles.schema import Mistake

SCRIPT = "repofiles_gateway.py"  # an entry is the gateway's own when its command names this file
TEMPLATE = Path(__file__).with_name("approval_hook.py")


@dataclass(frozen=True)
class Program:
    """What differs from one agent program to the next, as its vendor documents it."""

    title: str
    file: str  # where the program reads its hooks
    event: str  # the hooks it asks before a tool call
    command: str  # how it starts the script
    more: dict[str, str] = field(default_factory=dict)  # what else the entry says

    @property
    def script(self) -> str:
        return f"{self.file.split('/')[0]}/hooks/{SCRIPT}"


# Ask Git for the root before starting Python. A missing interpreter or root must produce a refusal.
# Claude can also launch from outside the project, with its project directory in the environment.
def command(script: str, *, claude: bool = False, phase: str = "") -> str:
    where = ' -C "${CLAUDE_PROJECT_DIR:-.}"' if claude else ""
    arg = f" {phase}" if phase else ""
    return f'root=$(git{where} rev-parse --show-toplevel) && python3 -I "$root/{script}"{arg} || exit 2'


PROGRAMS = {
    "claude": Program("Claude Code", ".claude/settings.json", "PreToolUse", command(f".claude/hooks/{SCRIPT}", claude=True), {"onFailure": "block"}),
    "codex": Program("Codex", ".codex/hooks.json", "PreToolUse", command(f".codex/hooks/{SCRIPT}"), {"onFailure": "block"}),
    "gemini": Program("Gemini CLI", ".gemini/settings.json", "BeforeTool", command(f".gemini/hooks/{SCRIPT}"), {"name": "repofiles-gateway"}),
}


def unchanged(text: str, path: str) -> bool:
    """Recognize only the complete generated script for this location, including a valid pin."""
    pin = re.search(r"(?m)^RULES_SHA256 = '([0-9a-f]{64})'$", text)
    return pin is not None and any(item.script == path and text == guarded(name, pin[1]) for name, item in PROGRAMS.items())


def guarded(name: str, fingerprint: str) -> str:
    """Pin the active profile in a separate gateway that denies errors."""
    if not re.fullmatch("[0-9a-f]{64}", fingerprint) or name not in (*PROGRAMS, "copilot"):
        raise Mistake("Verified gateways require a profile fingerprint")
    text = TEMPLATE.read_text("utf-8")
    return text.replace('PROGRAM = ""', f"PROGRAM = {name!r}").replace('RULES_SHA256 = ""', f"RULES_SHA256 = {fingerprint!r}")


def entry(name: str) -> dict[str, Any]:
    """The one entry that makes a program ask the script before each tool call."""
    program = PROGRAMS[name]
    handler: dict[str, Any] = {**program.more, "type": "command", "command": program.command}
    handler["timeout"] = 150000 if name == "gemini" else 150
    return {"matcher": "*", "hooks": [handler]}


def by_hand(name: str) -> str:
    """What to put in the program's file by hand, when repofiles can't: the file as it would be with nothing else in it."""
    return json.dumps({"hooks": {PROGRAMS[name].event: [entry(name)]}}, indent=2) + "\n"


def read(path: Path) -> str | None:
    """The text of a program's file. None when there is no file. A Mistake says what is in the way, in words that follow the file's name."""
    try:
        return path.read_bytes().decode("utf-8") if path.is_file() else None  # as it is, with its own line ends
    except UnicodeDecodeError:
        raise Mistake("isn't UTF-8 text") from None


def holds(now: str | None, name: str) -> bool:
    """Whether the program's file has a command of the gateway's in it. A Mistake says why the file can't be read."""
    return now is not None and any(_own(h) for one in _hooks(now, PROGRAMS[name])[2] for h in one["hooks"])


def left(root: Path, name: str) -> list[str]:
    """What is still in a repo of one program's gateway: its script, and its entry in the program's file."""
    program = PROGRAMS[name]
    path = root / program.file
    try:
        entered = holds(read(path), name)
    except Mistake:
        entered = SCRIPT.encode() in path.read_bytes()  # a file that can't be read, and that names the script
    return ([program.script] if (root / program.script).exists() else []) + ([f"the entry that names {SCRIPT} in {program.file}"] if entered else [])


def unmanaged(title: str, still: list[str]) -> str:
    return f"The {title} gateway has no write setting but these parts remain: {', '.join(still)}. It may still run. Choose write = true or false and review the files"


def off(title: str, still: list[str]) -> str:
    """What `apply` and `check` say when a profile switches a gateway off and part of it is still in the repo. One sentence for every program."""
    return f"The profile switches the {title} gateway off, and part of it is still in the repo: {', '.join(still)}. Take it out yourself: repofiles never deletes"


def registered(now: str | None, name: str) -> str:
    """The program's file with the gateway's entry in it. The entry is put in place, at the end of its list, or put right where
    it stands. Every other letter of the file stays as it was: its layout, its line ends, its order. When nothing has to
    change, the text comes back as it was. A Mistake says why the file can't be changed, in words that follow the file's name."""
    program, want = PROGRAMS[name], entry(name)
    if now is None:
        return by_hand(name)
    data, hooks, entries = _hooks(now, program)
    mine = [i for i, one in enumerate(entries) if any(_own(h) for h in one["hooks"])]
    if len(mine) > 1 or (mine and not all(_own(h) for h in entries[mine[0]]["hooks"])):
        raise Mistake(f"names {SCRIPT} more than once, or beside a command of your own. Leave it one entry of its own")
    if mine:
        previous = entries[mine[0]]
        if previous == want:
            return now
        if not _recognized(previous, program):
            raise Mistake(f"contains a custom command or options naming {SCRIPT}. Review the whole entry by hand")
    kept = [want if mine and i == mine[0] else one for i, one in enumerate(entries)] + ([] if mine else [want])
    after = _in_place(now, program.event, mine[0] if mine else None, want)
    try:
        good = after is not None and json.dumps(json.loads(after)) == json.dumps({**data, "hooks": {**hooks, program.event: kept}})
    except ValueError:
        good = False
    if not good:  # never write a file that would not hold exactly what it should
        raise Mistake("is laid out in a way that repofiles can't follow")
    return after


def _recognized(previous: dict, program: Program) -> bool:
    """Recognize the current command and earlier generated ones without adopting a user's command."""
    if set(previous) != {"matcher", "hooks"} or len(previous["hooks"]) != 1:
        return False
    handler = previous["hooks"][0]
    if handler.get("type") != "command" or set(handler) - {"type", "command", "name", "timeout", "onFailure"}:
        return False
    known = {program.command, f"python3 {program.script}"}
    if program == PROGRAMS["claude"]:
        known.add('python3 -I "${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel)}/.claude/hooks/repofiles_gateway.py"')
    elif program == PROGRAMS["gemini"]:
        known.add("python3 -I $GEMINI_PROJECT_DIR/.gemini/hooks/repofiles_gateway.py")
    else:
        known.add(f'python3 -I "$(git rev-parse --show-toplevel)/{program.script}"')
    return handler.get("command") in known


def _own(handler: dict[str, Any]) -> bool:
    return isinstance(handler.get("command"), str) and SCRIPT in handler["command"]


# Changing the owner's file in place. The text is plain JSON by now: `_hooks` has read it. So it is enough to know where each
# value begins and ends. The entry is put in the way its neighbours stand: on lines of its own where they do, and on the
# same line where they do not. What comes out is read again by `registered`, and a file that would not hold exactly what
# it should is never written.


@dataclass(frozen=True)
class _Value:
    kind: str  # object, array or other
    start: int
    end: int
    keys: tuple[str, ...] = ()  # of an object, in its order
    spans: tuple[tuple[int, int], ...] = ()  # of an object, each member from its key to the end of its value. Of an array, each element
    parts: tuple[_Value, ...] = ()  # the values of the members, or the elements


def _skip(text: str, at: int) -> int:
    while text[at] in " \t\r\n":
        at += 1
    return at


def _string_end(text: str, at: int) -> int:
    """One past the quote that closes the string that opens at `at`."""
    at += 1
    while text[at] != '"':
        at += 2 if text[at] == "\\" else 1
    return at + 1


def _value(text: str, at: int) -> _Value:
    """The value that begins at or after `at`, with where everything in it lies."""
    at = _skip(text, at)
    if text[at] == '"':
        return _Value("other", at, _string_end(text, at))
    if text[at] not in "{[":
        return _Value("other", at, re.compile(r"[^\s,\]}]+").match(text, at).end())
    closing, keys, spans, parts = "}" if text[at] == "{" else "]", [], [], []
    here = _skip(text, at + 1)
    while text[here] != closing:
        begin = here
        if closing == "}":
            here = _string_end(text, here)
            keys.append(json.loads(text[begin:here]))
            here = _skip(text, here) + 1  # past the colon
        part = _value(text, here)
        spans.append((begin, part.end))
        parts.append(part)
        here = _skip(text, part.end)
        if text[here] == ",":
            here = _skip(text, here + 1)
    return _Value("object" if closing == "}" else "array", at, here + 1, tuple(keys), tuple(spans), tuple(parts))


def _lead(text: str, at: int) -> str | None:
    """The spaces or tabs that stand before `at` on its line. None when something else stands there."""
    lead = text[text.rfind("\n", 0, at) + 1 : at]
    return None if lead.strip(" \t") else lead


def _as_text(value: Any, unit: str | None, lead: str | None, line: str) -> str:
    """A value as text: in the file's own layout, to stand on a line that begins with `lead`, or all on one line when there is no layout to follow."""
    if unit is None or lead is None:
        return json.dumps(value, ensure_ascii=False)
    return json.dumps(value, indent=unit, ensure_ascii=False).replace("\n", line + lead)


def _put(text: str, into: _Value, lead: str | None, unit: str | None, line: str, key: str | None, value: Any) -> str:
    """Add a member to an object, or an element to an array (no key), after what is there. `lead` is what the line of
    the object or array itself begins with."""
    name = "" if key is None else json.dumps(key, ensure_ascii=False) + ": "
    if into.spans:
        own, end = _lead(text, into.spans[-1][0]), into.spans[-1][1]
        if unit is None or own is None:  # its neighbours stand on one line, and so does this
            return text[:end] + ", " + name + _as_text(value, None, None, line) + text[end:]
        return text[:end] + "," + line + own + name + _as_text(value, unit, own, line) + text[end:]
    opening, closing = text[into.start], text[into.end - 1]
    if unit is None or lead is None:
        return text[: into.start] + opening + name + _as_text(value, None, None, line) + closing + text[into.end :]
    own = lead + unit
    return text[: into.start] + opening + line + own + name + _as_text(value, unit, own, line) + line + lead + closing + text[into.end :]


def _in_place(now: str, event: str, index: int | None, want: dict[str, Any]) -> str | None:
    """The file with the gateway's entry added at the end of its list, or put right where it stands (`index`), and not one
    other letter changed. None when the text can't be followed."""
    try:
        top = _value(now, 0)
        line = "\r\n" if "\r\n" in now else "\n"
        unit = (_lead(now, top.spans[0][0]) if top.spans else "  ") or None
        hooks = top.parts[top.keys.index("hooks")] if "hooks" in top.keys else None
        listed = hooks.parts[hooks.keys.index(event)] if hooks and event in hooks.keys else None
        if index is not None:
            start, end = listed.spans[index]
            return now[:start] + _as_text(want, unit, _lead(now, start), line) + now[end:]
        if listed:
            return _put(now, listed, _lead(now, hooks.spans[hooks.keys.index(event)][0]), unit, line, None, want)
        if hooks:
            return _put(now, hooks, _lead(now, top.spans[top.keys.index("hooks")][0]), unit, line, event, [want])
        return _put(now, top, _lead(now, top.start), unit, line, "hooks", {event: [want]})
    except (AttributeError, IndexError, TypeError, ValueError):
        return None


def _once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """A JSON object, read strictly. A key that is there twice would be lost when the file is written again."""
    seen: set[str] = set()
    for key, _ in pairs:
        if key in seen:
            raise Mistake(f"has the key {json.dumps(key)} twice")
        seen.add(key)
    return dict(pairs)


def _no(word: str) -> Any:
    """Python reads NaN and Infinity as numbers. JSON has no such words, and the program may not read them."""
    raise Mistake(f"isn't plain JSON: it holds {word}")


def _hooks(text: str, program: Program) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    """A program's file, read strictly: the whole of it, its `hooks`, and the entries of the one event."""
    try:
        data = json.loads(text, object_pairs_hook=_once, parse_constant=_no)
    except json.JSONDecodeError as e:
        raise Mistake(f"isn't plain JSON, at line {e.lineno}, column {e.colno}. A comment or a comma after the last item is enough to stop it") from None
    except RecursionError:
        raise Mistake("is nested too deeply to read") from None
    if not isinstance(data, dict):
        raise Mistake("should hold one JSON object, in curly brackets")
    hooks = data.get("hooks", {})
    entries = hooks.get(program.event, []) if isinstance(hooks, dict) else None
    if not isinstance(entries, list) or not all(isinstance(e, dict) and isinstance(e.get("hooks"), list) and all(isinstance(h, dict) for h in e["hooks"]) for e in entries):
        raise Mistake(f"doesn't keep its hooks the way {program.title} documents it: a list under hooks.{program.event}, and in each entry a list called hooks")
    if program == PROGRAMS["codex"]:
        # Codex ignores the entire file on a parse failure, even if our entry is correct.
        if set(data) - {"description", "hooks"} or (data.get("description") is not None and not isinstance(data["description"], str)):
            raise Mistake("can only contain hooks and an optional text description at the top level for Codex. Review the original by hand")
        for groups in hooks.values():
            for group in groups if isinstance(groups, list) else []:
                handlers = group.get("hooks") if isinstance(group, dict) else None
                if isinstance(handlers, list) and any(isinstance(h, dict) and h.get("onFailure") not in (None, "continue", "block") for h in handlers):
                    raise Mistake("contains an unknown onFailure value. Codex can skip the entire file")
    return data, hooks, entries
