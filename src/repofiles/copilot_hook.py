"""Standalone Copilot command hook. Copied to .github/hooks by repofiles."""

import fnmatch
import json
import os
import re
import sys
from pathlib import Path

EDITS = {"edit", "create", "write", "str_replace_editor", "write_file", "replace_string_in_file"}
LIMIT = 1_048_576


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


def patch_paths(args: object) -> list[str]:
    """Collect every file header, including both sides of a move. Never run the patch."""
    if isinstance(args, dict):
        keys = ("input", "patch", "patchText", "patch_text")
        if len(args) != 1 or not any(k in args for k in keys):
            raise ValueError
        args = next(iter(args.values()))
    if not isinstance(args, str) or len(args) > LIMIT:
        raise ValueError
    lines = args.strip().splitlines()
    if not lines or lines[0] != "*** Begin Patch" or lines[-1] != "*** End Patch":
        raise ValueError
    paths = []
    for line in lines[1:-1]:
        if line.startswith("*** "):
            if line == "*** End of File":
                continue
            directive, _, path = line.partition(":")
            if directive not in ("*** Add File", "*** Update File", "*** Delete File", "*** Move to") or not path.strip():
                raise ValueError
            paths.append(path.strip())
            if len(paths) > 64:
                raise ValueError
        elif not paths or (line and not line.startswith((" ", "+", "-", "@@"))):
            raise ValueError
    if not paths:
        raise ValueError
    return paths


def targets(event: dict, root: Path) -> list[tuple[Path, Path]]:
    args = event.get("toolArgs")
    if isinstance(args, str) and not args.lstrip().startswith("*** Begin Patch"):
        args = json.loads(args)
    if event["toolName"] == "apply_patch":
        names = patch_paths(args)
    else:
        if not isinstance(args, dict):
            raise ValueError
        if event["toolName"] == "str_replace_editor" and args.get("command") == "view":
            return []
        names = [args[k] for k in ("path", "file_path", "filePath") if k in args]
        if len(names) != 1 or not isinstance(names[0], str) or not names[0]:
            raise ValueError
    cwd = event.get("cwd", ".")
    if not isinstance(cwd, str):
        raise ValueError
    # Check both the path as written and where a symlink takes it.
    paths = [root / cwd / name for name in names]
    return [(Path(os.path.abspath(path)).relative_to(root), path.resolve().relative_to(root)) for path in paths]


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
            compile(data.decode("utf-8-sig"), "<edit>", "exec", dont_inherit=True)
        except UnicodeDecodeError:
            pass  # Still check whitespace and any remaining patch targets.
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
    if (tool not in EDITS and tool != "apply_patch") or (before and not policy["protected"]):
        return {}
    try:
        pairs = targets(event, root)
        if before:
            if any(matches(p.as_posix(), pattern) for pair in pairs for p in pair for pattern in policy["protected"]):
                return deny("This path is protected by the repository profile.")
            return {}
        for index, (_, real) in enumerate(pairs, 1):
            note = feedback(root / real, policy["after_edit"])
            if note:
                if len(pairs) > 1:
                    note["additionalContext"] = f"Patch target {index}. " + note["additionalContext"]
                return note
        return {}
    except (ValueError, OSError, RuntimeError):
        return deny("Cannot verify all edit paths inside this repository.") if before else {}


if __name__ == "__main__":
    payload = json.load(sys.stdin)
    settings = json.loads(os.environ["REPOFILES_COPILOT"])
    response = handle(payload, settings, Path(__file__).resolve().parents[2], sys.argv[1] == "pre")
    if response:
        print(json.dumps(response))
