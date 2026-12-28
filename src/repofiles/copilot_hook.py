"""Patch parsing and feedback for an already completed edit. This module never approves a request."""

from pathlib import Path

if __name__ == "__main__":
    raise SystemExit(2)

EDITS = {"edit", "create", "write", "str_replace_editor", "write_file", "replace_string_in_file"}
LIMIT = 1_048_576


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
        if line.lstrip().startswith("*** ") and not line.startswith("*** "):
            raise ValueError  # Never hide a possible second target in an indented marker.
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


def after_edit(tool: str, data: object, files: list[dict], root: Path, checks: list[str]) -> dict:
    """Use the same targets the gateway validated. Keep feedback out of the permission decision."""
    if tool not in EDITS and tool != "apply_patch":
        return {}
    if tool == "str_replace_editor" and isinstance(data, dict) and data.get("command") == "view":
        return {}
    for index, file in enumerate(files, 1):
        note = feedback(root / file["path"], checks)
        if note:
            if len(files) > 1:
                note["additionalContext"] = f"Patch target {index}. " + note["additionalContext"]
            return note
    return {}
