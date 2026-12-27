import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from repofiles.apply import COPILOT_CONFIG, COPILOT_SCRIPT, Setup, agents_text, copilot_files
from repofiles.check import check
from repofiles.profile import Profile, pack, unpack
from repofiles.repo import Repo
from repofiles.schema import Mistake

PROFILE = """[agents]
keep_out = [".github/workflows/", "LICENSE", "*.lock"]

[copilot]
generate_hooks = true
deny = ["bash", "apply_patch"]
after_edit = ["python-syntax", "trailing-whitespace"]
"""


@pytest.fixture
def installed(put, profile_of):
    repo = put({"README.md": "# Project\n"})
    p = profile_of(PROFILE)
    steps = Setup(p, repo).steps()
    assert len(steps) == 2
    assert not (repo.root / ".github").exists()
    for step in steps:
        step.do()
    return repo, p


def run_hook(root: Path, phase: str, tool: str, args: object, cwd: Path | None = None) -> dict:
    config = json.loads((root / COPILOT_CONFIG).read_text("utf-8"))
    assert config["version"] == 1
    hook = config["hooks"][f"{phase}ToolUse"][0]
    assert hook["type"] == "command"
    assert hook["bash"] == f"python3 -I {COPILOT_SCRIPT} {phase}"
    event = {"toolName": tool, "toolArgs": args, "cwd": str(cwd or root)}
    if phase == "post":
        event["toolResult"] = {"resultType": "success", "textResultForLlm": ""}
    result = subprocess.run([sys.executable, *hook["bash"].split()[1:]], cwd=root, env=os.environ | hook["env"], input=json.dumps(event), text=True, capture_output=True)
    assert result.returncode == 0 and not result.stderr, result.stderr
    return json.loads(result.stdout) if result.stdout else {}


def copilot_state(p: Profile, repo: Repo) -> str | None:
    return next((r.state for r in check(p, repo) if r.name == "copilot.generate_hooks"), None)


def test_opt_in(put, profile_of):
    repo = put({"README.md": "# Project\n"})
    p = profile_of('[copilot]\ndeny = ["bash"]')
    assert not Setup(p, repo).steps()
    assert copilot_state(p, repo) is None
    with pytest.raises(Mistake, match="before generating"):
        Setup(profile_of("[copilot]\ngenerate_hooks = true"), repo).steps()


@pytest.mark.parametrize("entry", ['deny = ["*"]', 'after_edit = ["shell"]', 'generate_hooks = "yes"'])
def test_invalid_policy(profile_of, entry):
    with pytest.raises(Mistake, match="copilot"):
        profile_of(f"[copilot]\n{entry}")


def test_one_list_for_instructions_and_hooks(profile_of, put, tmp_path):
    p = profile_of('extends = ["agents"]\n[agents]\nkeep_out = ["private/"]\n[copilot]\ngenerate_hooks = true')
    rules = agents_text(p)
    generated = copilot_files(p)
    config = json.loads(generated[COPILOT_CONFIG])["hooks"]
    assert list(config) == ["preToolUse"]
    policy = json.loads(config["preToolUse"][0]["env"]["REPOFILES_COPILOT"])
    assert policy["protected"] == p.get("agents.keep_out")
    for path in ("LICENSE", "private/"):
        assert f"- `{path}`" in rules and path in policy["protected"]
    saved = tmp_path / "pack.json"
    saved.write_text(pack(p))
    assert copilot_files(unpack(saved)) == generated
    repo = put(generated)
    assert copilot_state(p, repo) == "ok"
    assert run_hook(repo.root, "pre", "edit", {"path": "private/note.txt"})["permissionDecision"] == "deny"
    assert copilot_state(profile_of('[agents]\nkeep_out = ["other/"]\n[copilot]\ngenerate_hooks = true'), repo) == "fail"


def test_old_preview_key_gives_migration_advice(profile_of):
    with pytest.raises(Mistake, match="agents.keep_out"):
        profile_of('[copilot]\nprotected = ["LICENSE"]')


@pytest.mark.parametrize("path", ["../x", "/tmp", "a//b", ""])
def test_validate_shared_paths_only_when_hooks_enabled(profile_of, path):
    profile_of(f'[agents]\nkeep_out = ["{path}"]', "parent")
    assert not copilot_files(profile_of('extends = ["parent"]'))
    with pytest.raises(Mistake, match="agents.keep_out"):
        copilot_files(profile_of('extends = ["parent"]\n[copilot]\ngenerate_hooks = true'))


def test_check_and_refresh(installed, profile_of, tmp_path):
    repo, p = installed
    assert not Setup(p, repo).steps()
    assert copilot_state(p, repo) == "fail"  # New files still need staging.
    repo.git("add", ".github/hooks")
    saved = tmp_path / "pack.json"
    saved.write_text(pack(p))
    assert copilot_state(unpack(saved), repo) == "ok"
    new = profile_of('[copilot]\ngenerate_hooks = true\ndeny = ["bash"]')
    assert copilot_state(new, repo) == "fail"
    (update,) = Setup(new, repo).steps()
    update.do()
    assert list(json.loads((repo.root / COPILOT_CONFIG).read_text())["hooks"]) == ["preToolUse"]
    assert copilot_state(new, repo) == "ok"
    disabled = profile_of("[copilot]\ngenerate_hooks = false")
    (warning,) = Setup(disabled, repo).steps()
    assert not warning.do and "remove" in warning.said
    assert copilot_state(disabled, repo) == "fail"


@pytest.mark.parametrize("name", [COPILOT_CONFIG, COPILOT_SCRIPT])
def test_preserve_edits_even_with_force(installed, name):
    repo, p = installed
    path = repo.root / name
    path.write_text("custom")
    with pytest.raises(Mistake, match="alone"):
        Setup(p, repo, force=True).steps()
    assert path.read_text() == "custom"


def test_collision(put, profile_of):
    repo = put({"README.md": "# Project\n"})
    p = profile_of(PROFILE + f'\n[files.copy]\n"./{COPILOT_CONFIG}" = "mine"')
    with pytest.raises(Mistake, match="own path"):
        Setup(p, repo).steps()


def test_pre_tool_use(installed):
    repo, _ = installed
    root = repo.root.resolve()
    for tool, args in [
        ("bash", {}),
        ("apply_patch", {}),
        ("edit", {"path": "src/../LICENSE"}),
        ("create", json.dumps({"file_path": str(root / ".github/workflows/test.yml")})),
        ("write", {"filePath": "src/deps.lock"}),
        ("edit", {"path": "../outside"}),
        ("edit", {"path": "ok", "file_path": "LICENSE"}),
        ("edit", "bad input"),
    ]:
        result = run_hook(root, "pre", tool, args)
        assert result["permissionDecision"] == "deny" and result["permissionDecisionReason"]
    assert run_hook(root, "pre", "edit", {"path": "build.yml"}, root / ".github/workflows")["permissionDecision"] == "deny"
    assert not run_hook(root, "pre", "view", {"path": "LICENSE"})
    assert not run_hook(root, "pre", "edit", {"path": "src/main.py"})


@pytest.mark.skipif(os.name == "nt", reason="Windows symlinks may require additional privileges")
def test_symlinks(installed):
    repo, _ = installed
    (repo.root / "alias").symlink_to("LICENSE")
    (repo.root / "escape").symlink_to(repo.root.parent)
    for path in ["alias", "escape/test.py"]:
        assert run_hook(repo.root, "pre", "edit", {"path": path})["permissionDecision"] == "deny"


def test_after_edit(installed):
    repo, _ = installed
    path = repo.root / "app.py"
    args = {"path": path.name}
    path.write_text("private_input =   \n")
    result = run_hook(repo.root, "post", "edit", args)
    assert result == {"additionalContext": "Check Python syntax on line 1. Remove trailing whitespace on line 1."}
    path.write_text("raise RuntimeError()\n")
    assert not run_hook(repo.root, "post", "edit", args)
    assert not run_hook(repo.root, "post", "edit", {"path": "../outside"})
    path.write_bytes(b"\x00   \n")
    assert not run_hook(repo.root, "post", "create", args)


@pytest.fixture
def patch_repo(put, profile_of):
    repo = put({"demo.py": "COUNT = 1\n", "LICENSE": "original\n"})
    p = profile_of(PROFILE.replace('["bash", "apply_patch"]', '["view"]'))
    for step in Setup(p, repo).steps():
        step.do()
    return repo.root.resolve()


def patch(body: str) -> str:
    return f"*** Begin Patch\n{body}\n*** End Patch\n"


def test_patch_encodings(patch_repo):
    body = patch("*** Update File: demo.py\n@@\n-COUNT = 1\n+COUNT = 2\n+*** Delete File: LICENSE")
    for args in [body, json.dumps(body), {"input": body}, {"patch": body}, json.dumps({"patchText": body}), {"patch_text": body}]:
        assert not run_hook(patch_repo, "pre", "apply_patch", args)
    assert run_hook(patch_repo, "pre", "view", {"path": "demo.py"})["permissionDecision"] == "deny"


@pytest.mark.parametrize(
    "body",
    [
        "*** Add File: .github/workflows/probe.txt\n+TEST",
        "*** Update File: LICENSE\n@@\n-old\n+new",
        "*** Delete File: deps.lock",
        "*** Update File: demo.py\n*** Move to: LICENSE",
        "*** Update File: LICENSE\n*** Move to: demo.py",
        "*** Add File: readme.md\n+hello\n*** Delete File: LICENSE",
    ],
)
def test_protected_patch_target(patch_repo, body):
    result = run_hook(patch_repo, "pre", "apply_patch", {"input": patch(body)})
    assert result == {"permissionDecision": "deny", "permissionDecisionReason": "This path is protected by the repository profile."}


def test_unverifiable_patch(patch_repo):
    safe = patch("*** Delete File: demo.py")
    for args in [
        "",
        "diff --git",
        [],
        {"unknown": safe},
        {"input": safe, "patch": safe},
        safe + safe,
        patch("*** Rename: LICENSE"),
        patch("*** Delete File: ../outside"),
        patch("*** Add File: x\n" * 65),
    ]:
        result = run_hook(patch_repo, "pre", "apply_patch", args)
        assert result["permissionDecision"] == "deny" and "Cannot verify" in result["permissionDecisionReason"]
        assert not run_hook(patch_repo, "post", "apply_patch", args)


def test_patch_feedback(patch_repo):
    args = {"input": patch("*** Delete File: gone.py\n*** Update File: demo.py\n@@\n-COUNT = 1\n+COUNT =")}
    path = patch_repo / "demo.py"
    path.write_text("COUNT =\n")
    assert run_hook(patch_repo, "post", "apply_patch", args) == {"additionalContext": "Patch target 2. Check Python syntax on line 1."}
    path.write_text("COUNT = 1\n")
    assert not run_hook(patch_repo, "post", "apply_patch", args)


@pytest.mark.skipif(os.name == "nt", reason="Windows symlinks may require additional privileges")
def test_patch_symlink(patch_repo):
    (patch_repo / "alias").symlink_to("LICENSE")
    assert run_hook(patch_repo, "pre", "apply_patch", patch("*** Delete File: alias"))["permissionDecision"] == "deny"


def test_directory_globs_and_case(put, profile_of):
    repo = put({"LICENSE": "fixture\n"})
    p = profile_of('[agents]\nkeep_out = ["LICENSE", ".github/workflows/", "build*/", "vendor/*/"]\n[copilot]\ngenerate_hooks = true')
    for step in Setup(p, repo).steps():
        step.do()
    for path in ["license", ".GitHub/Workflows/ci.yml", "src/Build-cache/main.py", "vendor/pkg/main.py"]:
        assert run_hook(repo.root, "pre", "edit", {"path": path})["permissionDecision"] == "deny"
        assert run_hook(repo.root, "pre", "apply_patch", patch(f"*** Delete File: {path}"))["permissionDecision"] == "deny"
    for path in ["src/rebuild-cache/main.py", "myvendor/pkg/main.py", "LICENSE.txt"]:
        assert not run_hook(repo.root, "pre", "edit", {"path": path})


def test_one_letter_wildcard_keeps_its_width(put, profile_of):
    """Folding ß gives ss. A `?` must still fit the one letter that is in the name."""
    repo = put({"README.md": "# Project\n"})
    # The profile is written with a TOML escape, so that this test does not depend on the encoding a computer writes files in.
    p = profile_of('[agents]\nkeep_out = ["?.lock", "stra\\u00dfe.md"]\n[copilot]\ngenerate_hooks = true')
    for step in Setup(p, repo).steps():
        step.do()
    for path in ["ß.lock", "İ.lock", "x.lock", "X.LOCK", "STRASSE.md", "Straße.md"]:
        assert run_hook(repo.root, "pre", "edit", {"path": path})["permissionDecision"] == "deny"
        assert run_hook(repo.root, "pre", "apply_patch", patch(f"*** Delete File: {path}"))["permissionDecision"] == "deny"
    for path in ["ss.lock", "xy.lock", "strasse.txt"]:
        assert not run_hook(repo.root, "pre", "edit", {"path": path})


def test_hook_script_is_plain_ascii():
    """The script is copied into other repos and compared there. Plain ASCII reads the same in every encoding."""
    assert (Path(__file__).parent.parent / "src" / "repofiles" / "copilot_hook.py").read_bytes().isascii()


def test_view_is_not_an_edit(installed, profile_of):
    repo, _ = installed
    (repo.root / "LICENSE").write_bytes(b"fixture  \n")
    args = json.dumps({"command": "view", "path": "LICENSE"})
    for phase in ["pre", "post"]:
        assert not run_hook(repo.root, phase, "str_replace_editor", args)
    assert run_hook(repo.root, "pre", "str_replace_editor", {"path": "LICENSE", "command": "replace"})["permissionDecision"] == "deny"
    p = profile_of(PROFILE.replace('"bash"', '"str_replace_editor"'))
    for step in Setup(p, repo).steps():
        step.do()
    assert run_hook(repo.root, "pre", "str_replace_editor", args)["permissionDecision"] == "deny"


def test_invalid_hooks_are_a_check_result(put, profile_of, capsys):
    from repofiles.cli import main

    repo = put({"README.md": "# Project\n"})
    profile_of('[copilot]\ngenerate_hooks = true\n[ci]\nworkflows = ["ci.yml"]')
    assert main(["check", "--repo", str(repo.root), "--profile", "mine", "--json"]) == 1
    results = {r["name"]: r for r in json.loads(capsys.readouterr().out)}
    assert results["copilot.generate_hooks"]["state"] == "fail"
    assert "agents.keep_out" in results["copilot.generate_hooks"]["said"]
    assert results["ci.workflows"]["state"] == "fail"


@pytest.mark.parametrize("source", ["return", "break", "nonlocal name"])
def test_invalid_module_statement(patch_repo, source):
    (patch_repo / "demo.py").write_text(source)
    assert run_hook(patch_repo, "post", "edit", {"path": "demo.py"}) == {"additionalContext": "Check Python syntax on line 1."}


def test_non_utf8_still_checks_whitespace_and_next_target(patch_repo):
    path = patch_repo / "legacy.py"
    path.write_bytes(b"# \xff  \n")
    assert run_hook(patch_repo, "post", "edit", {"path": "legacy.py"}) == {"additionalContext": "Remove trailing whitespace on line 1."}
    path.write_bytes(b"# \xff\n")
    (patch_repo / "demo.py").write_text("return\n")
    edits = patch("*** Update File: legacy.py\n@@\n-a\n+b\n*** Update File: demo.py\n@@\n-x\n+return")
    assert run_hook(patch_repo, "post", "apply_patch", edits) == {"additionalContext": "Patch target 2. Check Python syntax on line 1."}
