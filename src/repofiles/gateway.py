"""The repofiles gateway for the agent programs that keep their hooks in a JSON file the repo's owner may already have.

For each program there is a script that judges a tool call. Nothing here writes a file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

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
# as text, already quoted, so its variable stands without quotes.
PROGRAMS = {
    "claude": Program("Claude Code", ".claude/settings.json", "PreToolUse", 'python3 -I "${CLAUDE_PROJECT_DIR}/.claude/hooks/repofiles_gateway.py"'),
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
