"""The repofiles gateway. An agent program asks this script before each tool call, and the script may refuse the call.

`repofiles apply` wrote this file from a profile. Change the rules in the profile, not here.
It needs Python 3.9 or later and nothing else. It reads one tool call as JSON on stdin, and never prints or stores it.
Exit code 0 lets the call through and prints nothing. Exit code 2 refuses the call and says why on stderr.
"""

from __future__ import annotations

import contextlib
import fnmatch
import json
import os
import re
import sys
import unicodedata

# The rules, from the profile. `repofiles apply` writes these three lines.
PROGRAM = ""
KEEP_OUT = []
DENY_TOOLS = []

# The tools of each program that change one file, and the fields of the tool's input that name the file.
FILE_TOOLS = {
    "claude": {"Write": ("file_path",), "Edit": ("file_path",), "MultiEdit": ("file_path",), "NotebookEdit": ("notebook_path", "file_path")},
    "gemini": {"write_file": ("file_path",), "replace": ("file_path",)},
}
# The tools of each program that carry a patch, and the field that holds the text of the patch.
PATCH_TOOLS = {"codex": {"apply_patch": "command"}}
# The lines of a patch that name a file.
PATCH_LINES = ("*** Add File", "*** Update File", "*** Delete File", "*** Move to")

# What a refused call is told, in one sentence: which rule refused it, and how to go on. The gap takes a rule from the lists above.
NO_TOOL = "The repofiles gateway refused this call because the tool {} is in deny_tools for this repository, so do the work another way or ask the repository's owner."
NO_PATH = "The repofiles gateway refused this edit because it changes a path that matches {} in agents.keep_out, so leave that path as it is and ask the repository's owner before changing it."


def same(name: str, glob: str) -> bool:
    """Compare without regard to case. Folding can turn one letter into two (the German sharp s into ss), and then `?` no longer fits,
    so the name is also compared letter for letter. Either way may say yes: one file too many protected is the safe mistake."""
    return fnmatch.fnmatchcase(name.casefold(), glob.casefold()) or re.match(fnmatch.translate(glob), name, re.IGNORECASE) is not None


def matches(path: str, pattern: str) -> bool:
    """Match a name anywhere, a path from the top, or a directory and its contents."""
    if pattern.endswith("/"):
        # Compare complete components so build*/ matches build-x/ but not rebuild-x/.
        parts, wanted = path.split("/"), pattern[:-1].split("/")
        return any(all(same(parts[start + i], glob) for i, glob in enumerate(wanted)) for start in range(len(parts) - len(wanted) + 1))
    return same(path, pattern) or ("/" not in pattern and same(path.rsplit("/", 1)[-1], pattern))


def patch_paths(text: str) -> list[str]:
    """Every path that a patch names: the files it adds, updates and deletes, and the place it moves a file to. The patch is never run."""
    paths = []
    for line in text.split("\n"):
        directive, _, path = line.strip().partition(":")
        if directive in PATCH_LINES and path.strip():
            paths.append(path.strip())
    return paths


def targets(tool: str, args: object) -> list[str]:
    """The paths a tool call would change, as the call spells them. Empty when the tool changes no file, or the call names none."""
    if not isinstance(args, dict):
        return []
    names = [args.get(field) for field in FILE_TOOLS.get(PROGRAM, {}).get(tool, ())]
    field = PATCH_TOOLS.get(PROGRAM, {}).get(tool)
    patch = args.get(field) if field else None
    return [name for name in names if isinstance(name, str) and name] + (patch_paths(patch) if isinstance(patch, str) else [])


def fold(name: str) -> str:
    """One name of a path, for comparing. Capital letters do not count, and neither does the way an accent is stored."""
    return unicodedata.normalize("NFC", name).casefold()


def below(path: str, root: str) -> str:
    """The path as it is seen from the root, with forward slashes. Empty when it does not lie below the root."""
    parts, top = (p.replace(os.sep, "/").rstrip("/").split("/") for p in (path, root))
    return "/".join(parts[len(top) :]) if [fold(p) for p in parts[: len(top)]] == [fold(p) for p in top] else ""


def places(name: str, cwd: str, roots: list[str]) -> list[str]:
    """Where a path lies in the repository, as it is written and as links resolve it. Empty for a path outside the repository."""
    full = os.path.join(cwd, name)  # a full path stands by itself, and any other starts at the working folder
    found = [below(spelling, root) for spelling in (os.path.abspath(full), os.path.realpath(full)) for root in roots]
    return [path for path in found if path]


def refusal(event: object, roots: list[str]) -> str | None:
    """Why a tool call is refused, in one sentence. None lets it through, and so does everything that cannot be read."""
    tool = event.get("tool_name") if isinstance(event, dict) else None
    if not isinstance(tool, str):
        return None
    for denied in DENY_TOOLS:
        if tool == denied:
            return NO_TOOL.format(ascii(denied))
    cwd = event.get("cwd")
    if not isinstance(cwd, str) or not cwd:
        cwd = os.getcwd()
    for name in targets(tool, event.get("tool_input")):
        for path in places(name, cwd, roots):
            for pattern in KEEP_OUT:
                if matches(path, pattern):
                    return NO_PATH.format(ascii(pattern))
    return None


def main() -> int:
    try:
        top = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # this file lies two folders below the top of the repository
        why = refusal(json.loads(sys.stdin.buffer.read()), [top, os.path.realpath(top)])
    except Exception:  # A traceback could show what was read on stdin, and each program lets a call through when its hook fails. So let it through here too, in silence.
        return 0
    if why is None:
        return 0
    with contextlib.suppress(Exception):  # nobody may be listening on stderr, and whatever becomes of the sentence, the call stays refused
        sys.stderr.write(why + "\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
