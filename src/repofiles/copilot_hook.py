"""Standalone Copilot command hook. Copied to .github/hooks by repofiles."""

import ast
import fnmatch
import json
import os
import sys
from pathlib import Path

EDITS = {"edit", "create", "write", "str_replace_editor", "write_file", "replace_string_in_file"}
LIMIT = 1_048_576


def matches(path: str, pattern: str) -> bool:
    """Match a name anywhere, a path from the top, or a directory and its contents."""
    if pattern.endswith("/"):
        return f"/{pattern}" in f"/{path}/"
    return fnmatch.fnmatchcase(path, pattern) or ("/" not in pattern and fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], pattern))


def target(event: dict, root: Path) -> tuple[Path, Path]:
    args = event.get("toolArgs")
    if isinstance(args, str):
        args = json.loads(args)
    if not isinstance(args, dict):
        raise ValueError
    names = [args[k] for k in ("path", "file_path", "filePath") if k in args]
    if len(names) != 1 or not isinstance(names[0], str) or not names[0]:
        raise ValueError
    cwd = event.get("cwd", ".")
    if not isinstance(cwd, str):
        raise ValueError
    path = root / cwd / names[0]
    # Check both the path as written and where a symlink takes it.
    return Path(os.path.abspath(path)).relative_to(root), path.resolve().relative_to(root)


def feedback(path: Path, checks: list[str]) -> dict:
    if not path.is_file() or path.stat().st_size > LIMIT:
        return {}
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT or b"\0" in data:
        return {}
    notes = []
    if "python-syntax" in checks and path.suffix == ".py":
        try:
            ast.parse(data.decode("utf-8-sig"))
        except SyntaxError as err:
            notes.append(f"Check Python syntax on line {err.lineno}.")
    if "trailing-whitespace" in checks:
        for number, line in enumerate(data.splitlines(), 1):
            if line.endswith((b" ", b"\t")):
                notes.append(f"Remove trailing whitespace on line {number}.")
                break
    return {"additionalContext": " ".join(notes)} if notes else {}


def deny(reason: str) -> dict:
    return {"permissionDecision": "deny", "permissionDecisionReason": reason}


def handle(event: dict, policy: dict, root: Path, before: bool) -> dict:
    tool = event.get("toolName")
    if not isinstance(tool, str) or not tool:
        return deny("Missing tool name.") if before else {}
    if before and tool in policy["deny"]:
        return deny("This tool is disabled by the repository profile.")
    if tool not in EDITS or (before and not policy["protected"]):
        return {}
    try:
        name, real = target(event, root)
        if before:
            if any(matches(p.as_posix(), pattern) for p in (name, real) for pattern in policy["protected"]):
                return deny("This path is protected by the repository profile.")
            return {}
        return feedback(root / real, policy["after_edit"])
    except (ValueError, OSError, RuntimeError):
        return deny("Cannot verify a single edit path inside this repository.") if before else {}


if __name__ == "__main__":
    payload = json.load(sys.stdin)
    settings = json.loads(os.environ["REPOFILES_COPILOT"])
    response = handle(payload, settings, Path(__file__).resolve().parents[2], sys.argv[1] == "pre")
    if response:
        print(json.dumps(response))
