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
TEMPLATE = Path(__file__).with_name("gateway_hook.py")
RULES = re.compile(r"(?m)^(PROGRAM|KEEP_OUT|DENY_TOOLS) = .*$")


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


# Each command finds the top of the repo the way the vendor's own examples do. Gemini CLI puts the folder into the command
# as text, already quoted, so its variable stands without quotes. Other programs run Claude Code's entry too, and not all of
# them are known to set its variable. Without it the script would not be found, and a script that is not found refuses every
# call. So that one entry asks Git for the top of the repo when the variable is missing.
PROGRAMS = {
    "claude": Program("Claude Code", ".claude/settings.json", "PreToolUse", 'python3 -I "${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel)}/.claude/hooks/repofiles_gateway.py"'),
    "codex": Program("Codex", ".codex/hooks.json", "PreToolUse", 'python3 -I "$(git rev-parse --show-toplevel)/.codex/hooks/repofiles_gateway.py"'),
    "gemini": Program("Gemini CLI", ".gemini/settings.json", "BeforeTool", "python3 -I $GEMINI_PROJECT_DIR/.gemini/hooks/repofiles_gateway.py", {"name": "repofiles-gateway"}),
}


def script(name: str, keep_out: list[str], deny_tools: list[str]) -> str:
    """The script for one program: the shared one, with the program's name and its rules in the three lines at the top."""
    rules = {"PROGRAM": name, "KEEP_OUT": keep_out, "DENY_TOOLS": deny_tools}
    return RULES.sub(lambda line: f"{line[1]} = {ascii(rules[line[1]])}", TEMPLATE.read_text("utf-8"))


def unchanged(text: str) -> bool:
    """Whether a file is the script as this version writes it, whatever rules it holds. If so, nobody changed it by hand."""
    return RULES.sub(r"\1 =", text) == RULES.sub(r"\1 =", TEMPLATE.read_text("utf-8"))


def entry(name: str) -> dict[str, Any]:
    """The one entry that makes a program ask the script before each tool call."""
    program = PROGRAMS[name]
    return {"matcher": "*", "hooks": [{**program.more, "type": "command", "command": program.command}]}


def by_hand(name: str) -> str:
    """What to put in the program's file by hand, when repofiles can't: the file as it would be with nothing else in it."""
    return _text({"hooks": {PROGRAMS[name].event: [entry(name)]}})


def read(path: Path) -> str | None:
    """The text of a program's file. None when there is no file. A Mistake says what is in the way, in words that follow the file's name."""
    try:
        return path.read_text("utf-8") if path.is_file() else None
    except UnicodeDecodeError:
        raise Mistake("isn't UTF-8 text") from None


def registered(now: str | None, name: str, on: bool) -> str | None:
    """The program's file as it should be: with the gateway's entry when `on`, and without it when not. None means no file.
    Everything else in the file stays, in its order. When nothing has to change, the text comes back as it was.
    A Mistake says why the file can't be changed, in words that follow the file's name."""
    program = PROGRAMS[name]
    data, hooks, entries = _hooks(now, program) if now is not None else ({}, {}, [])
    want, kept, placed = entry(name) if on else None, [], False
    for one in entries:
        others = [h for h in one["hooks"] if not _own(h)]
        if len(others) == len(one["hooks"]):
            kept.append(one)
        elif others:
            kept.append({**one, "hooks": others})  # the owner put a command beside the gateway's: theirs stays where it is
        elif want and not placed:
            kept.append(want)  # in the place it had
            placed = True
    if want and not placed:
        kept.append(want)
    if kept == entries and now is not None:
        return now
    hooks = {**hooks, program.event: kept} if kept else {k: v for k, v in hooks.items() if k != program.event}
    data = {**data, "hooks": hooks} if hooks else {k: v for k, v in data.items() if k != "hooks"}
    return _text(data) if data else None


def _own(handler: dict[str, Any]) -> bool:
    return isinstance(handler.get("command"), str) and SCRIPT in handler["command"]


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
    return data, hooks, entries


def _text(data: dict[str, Any]) -> str:
    try:
        text = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        text.encode("utf-8")
    except UnicodeEncodeError:  # half a pair of surrogates, written as \ud83d: it can only stay an escape
        text = json.dumps(data, indent=2) + "\n"
    except ValueError:  # a number such as 1e999 was read as infinity, and JSON can't say that
        raise Mistake("holds a number that is too large to write again") from None
    return text
