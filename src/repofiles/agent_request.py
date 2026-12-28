"""Recognize file operations. An event describes a request, never the caller's identity."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from repofiles import apply, arbiter, copilot_hook, gateway, gateway_hook, passkey, profile, safeio
from repofiles.profile import Profile
from repofiles.repo import Repo
from repofiles.schema import Mistake

CONTROL = [".git/", ".claude/", ".codex/", ".gemini/", ".github/hooks/", ".github/repofiles.json", ".mcp.json"]
REFUSED = "Unsupported or prohibited file operation"


def inputs(program: str, event: dict) -> tuple[str, object, list[str]]:
    copilot = program == "copilot"
    tool = event.get("toolName" if copilot else "tool_name")
    data = event.get("toolArgs" if copilot else "tool_input")
    if not isinstance(tool, str) or not tool:
        raise Mistake(REFUSED)
    if copilot and isinstance(data, str) and not data.lstrip().startswith("*** Begin Patch"):
        data = passkey.unique(data.encode())
    if tool == "apply_patch" and program in {"codex", "copilot"}:
        if program == "codex":
            if not isinstance(data, dict) or set(data) != {"command"} or not isinstance(data["command"], str):
                raise Mistake(REFUSED)
            return tool, data, copilot_hook.patch_paths(data["command"])
        return tool, data, copilot_hook.patch_paths(data)
    if not isinstance(data, dict):
        raise Mistake(REFUSED)
    if copilot and tool in copilot_hook.EDITS | {"view"}:
        keys = ("path", "file_path", "filePath")
    elif tool == {"claude": "Read", "gemini": "read_file"}.get(program):
        keys = ("file_path",)
    else:
        keys = gateway_hook.FILE_TOOLS.get(program, {}).get(tool, ())
    paths = [data[key] for key in keys if key in data]
    if len(paths) != 1 or not isinstance(paths[0], str) or not paths[0]:
        raise Mistake(REFUSED)
    # Ambiguous targets cannot enter the approval path.
    if any(key in data and key not in keys for key in ("file_path", "filePath", "path", "notebook_path", "destination", "new_path")):
        raise Mistake(REFUSED)
    return tool, data, paths


def describe(program: str, event: dict, repo: Repo, p: Profile) -> dict:
    choices = apply.hook_for(p, program)
    tool, data, names = inputs(program, event)
    if choices.get("write") is not True or tool in choices.get("deny_tools", []):
        raise Mistake(REFUSED)
    protected = CONTROL + apply.keep_out(p, program)
    base = repo.root.resolve()
    folder = event.get("cwd", os.getcwd())
    if not isinstance(folder, str) or not folder:
        raise Mistake(REFUSED)
    cwd = base / folder
    if not cwd.is_dir() or cwd.absolute() != cwd.resolve() or not cwd.resolve().is_relative_to(base):
        raise Mistake(REFUSED)
    targets = []
    for name in names:
        path = cwd / name
        if not path.is_relative_to(base) or "\\" in name or any(ord(c) < 32 for c in name):
            raise Mistake(REFUSED)
        relative = path.relative_to(base).as_posix()
        if any(gateway_hook.matches(relative, pattern) for pattern in protected):
            raise Mistake(REFUSED)
        file = safeio.local(base, relative)
        if file.exists() and file.stat().st_size > 8 * 1024 * 1024:
            raise Mistake(REFUSED)
        before = safeio.snapshot(file)
        targets.append({"path": relative, "previous_sha256": passkey.fingerprint(before[0]) if before else None, "mode": oct(before[1]) if before else None})
    return {"program": program, "tool": tool, "files": targets, "cwd": str(cwd), "input": data, "event_sha256": passkey.fingerprint(passkey.canonical(event))}


def authorize(program: str, expected: str, script: Path, before: bool) -> None:
    root = script.resolve().parents[2]
    repo = Repo(root)
    if repo.root.resolve() != root or program not in (*gateway.PROGRAMS, "copilot"):
        raise Mistake(REFUSED)
    p = profile.load(repo.names())
    if not profile.trusted(p) or p.get("arbiter") != passkey.METHOD or p.fingerprint != expected:
        raise Mistake(REFUSED)
    name = apply.COPILOT_SCRIPT if program == "copilot" else gateway.PROGRAMS[program].script
    if safeio.local(root, name) != script.absolute() or script.read_text("utf-8") != gateway.guarded(program, p.fingerprint):
        raise Mistake(REFUSED)
    raw = sys.stdin.buffer.read(arbiter.MAXIMUM + 1)
    if len(raw) > arbiter.MAXIMUM:
        raise Mistake(REFUSED)
    event = passkey.unique(raw)
    if not before:
        if program != "copilot":
            raise Mistake(REFUSED)
        describe(program, event, repo, p)
        print(json.dumps(copilot_hook.handle(event, {"after_edit": p.get("agents.after_edit", [])}, root, False)))
        return
    arbiter.approve(p, repo, "Agent file operation", lambda: describe(program, event, repo, p))
