import json
import re
import runpy
from pathlib import Path

from conftest import git

from repofiles import __version__, profile
from repofiles.apply import Setup
from repofiles.cli import EXAMPLE, FIRST, main, parser
from repofiles.profile import listing

TOP = Path(__file__).parents[1]


def test_the_settings_page_is_up_to_date():
    assert runpy.run_path(str(TOP / "docs/make_settings.py"))["text"]() == (TOP / "docs/settings.md").read_text("utf-8"), "run python docs/make_settings.py"


def test_every_command_and_profile_in_the_readme_exists():
    text = (TOP / "README.md").read_text("utf-8")
    known = parser()._subparsers._group_actions[0].choices
    used = set(re.findall(r"`?repofiles ([a-z]+)", "\n".join(re.findall(r"```bash\n(.*?)```", text, re.S)) + "\n".join(re.findall(r"`repofiles [a-z]+", text))))
    assert used and used <= set(known), used - set(known)
    table = re.search(r"\| Profile \| For \|\n(.*?)\n\n", text, re.S)[1]
    assert set(re.findall(r"`([a-z-]+)`", table)) == {n for n, _, _ in listing()}


def test_the_readme_applies_one_profile_to_two_repos(tmp_path, monkeypatch):
    intro = (TOP / "README.md").read_text("utf-8").split("## Set up your first repo\n", 1)[1].split("\n## ", 1)[0]
    setup, select, install = re.findall(r"```bash\n(.*?)```", intro, re.S)
    (settings,) = re.findall(r"```toml\n(.*?)```", intro, re.S)

    def commands(block: str) -> None:
        for line in block.splitlines():
            name, *args = line.split()
            assert name == "repofiles" and main(args) == 0

    commands(setup)
    mine = profile.home() / "profiles/mine/profile.toml"
    with mine.open("a", encoding="utf-8") as stream:
        stream.write("\n" + settings)
    for project in ("website", "command line tool"):
        folder = tmp_path / project
        folder.mkdir()
        git(folder, "init", "-q")
        monkeypatch.chdir(folder)
        commands(select)
        assert not (folder / ".git/hooks/pre-commit").exists()
        commands(install)
        assert not (folder / ".repofiles").exists() and not (folder / "AGENTS.md").exists()
        (folder / "README.md").write_text(project)
        git(folder, "add", "README.md")
        git(folder, "commit", "-qm", "First file")
        head = git(folder, "rev-parse", "HEAD").stdout
        file = folder / ".env"
        file.write_bytes(b"local fixture\n")
        git(folder, "add", ".env")
        stopped = git(folder, "commit", "-qm", "Forbidden file", ok=False)
        assert stopped.returncode and ".env shouldn't be committed" in stopped.stderr
        assert git(folder, "rev-parse", "HEAD").stdout == head and file.read_bytes() == b"local fixture\n"
        assert main(["check"]) == 1
        assert main(["pack"]) == 0
        assert json.loads((folder / ".github/repofiles.json").read_bytes())["settings"]["files.forbidden"] == [".env"]
    assert list(profile.repos().values()) == [["mine"], ["mine"]]
    assert main(["use", "team", "python"]) == 0
    assert main(["show"]) == 0 and sorted(profile.repos().values()) == [["mine"], ["team", "python"]]


def test_the_readme_shares_agent_instructions_without_installing_a_gateway(put, monkeypatch, capsys):
    page = (TOP / "README.md").read_text("utf-8").split("## Give your agents the same instructions\n", 1)[1].split("\n## A note from", 1)[0]
    (instructions,) = re.findall(r"```markdown\n(.*?)```", page, re.S)
    (settings,) = re.findall(r"```toml\n(.*?)```", page, re.S)
    (link,) = re.findall(r"`(read_first = \[.*?\])`", page)
    repo = put({"AGENTS.md": "# Project notes\n", "CLAUDE.md": "Existing directions\n"})
    monkeypatch.chdir(repo.root)
    assert main(["init"]) == 0
    mine = profile.home() / "profiles/mine"
    rules = mine / "agents/project.md"
    rules.write_text(instructions, encoding="utf-8")
    config = mine / "profile.toml"
    header = config.read_text("utf-8").split("[agents]\n", 1)[0]
    config.write_text(header + settings, encoding="utf-8")
    assert main(["use", "mine"]) == main(["diff"]) == 0
    shared = repo.root / "AGENTS.md"
    other = repo.root / "CLAUDE.md"
    assert shared.read_bytes() == b"# Project notes\n"
    assert main(["apply"]) == main(["check"]) == 0
    text = shared.read_text("utf-8")
    assert text.startswith("# Project notes\n") and instructions.strip() in text
    assert "## Ask before changing\n\n- `migrations/`\n\n## How we work" in text
    assert "## Read first" not in text
    config.write_text(header + settings + link + "\n", encoding="utf-8")
    assert main(["apply"]) == 0
    assert "](MCP.md)" in shared.read_text("utf-8")
    capsys.readouterr()
    assert main(["check"]) == 1 and "MCP.md" in capsys.readouterr().out
    guide = repo.root / "MCP.md"
    assert not guide.exists()
    guide.write_bytes(b"Ask before using external tools.\n")
    assert main(["check"]) == 0
    before = shared.read_bytes()
    assert main(["apply"]) == 0 and shared.read_bytes() == before
    assert other.read_bytes() == b"Existing directions\n"
    with rules.open("a", encoding="utf-8") as stream:
        stream.write("- Summarize the changes before committing.\n")
    assert main(["check"]) == 1 and main(["diff"]) == 0 and shared.read_bytes() == before
    assert main(["apply"]) == main(["check"]) == 0
    before = shared.read_bytes()
    assert before.startswith(b"# Project notes\n") and before.count(b"## How we work") == 1 and b"Summarize the changes" in before
    with config.open("a", encoding="utf-8") as stream:
        stream.write("claude = true\n")
    assert main(["apply"]) == main(["apply"]) == 0
    assert other.read_bytes() == b"@AGENTS.md\n\nExisting directions\n"
    assert shared.read_bytes() == before and guide.read_bytes() == b"Ask before using external tools.\n"
    assert all(not (repo.root / name).exists() for name in (".claude", ".codex", ".gemini", ".github", "GEMINI.md", ".mcp.json"))


def test_the_first_optional_gateway_example_selects_only_codex(put, profile_of):
    repo = put({"README.md": "# Example\n"})
    body = (TOP / "README.md").read_text("utf-8").split("### The repofiles gateway\n", 1)[1]
    example = re.search(r"```toml\n(.*?)```", body, re.S)[1]
    p = profile_of(example, files={"agents/project.md": "Check the tests first.\n"})
    assert p.get("agents.hooks") == {"codex": {"write": True}}
    assert p.get("arbiter") == {"method": "webauthn"} and not p.get("agents.claude")
    plan = "\n".join(step.said for step in Setup(p, repo).steps())
    assert "AGENTS.md" in plan and ".codex/hooks.json" in plan and ".codex/hooks/repofiles_gateway.py" in plan
    assert all(name not in plan for name in ("CLAUDE.md", ".claude/", ".gemini/", ".github/hooks/"))
    assert not (repo.root / ".codex").exists()


def test_release_links_work_outside_github_and_match_the_package():
    text = (TOP / "README.md").read_text("utf-8")
    release = f"https://github.com/aabiro/repofiles/blob/v{__version__}/"
    links = re.findall(r"\]\(([^ )]+)\)", text)
    assert links and all(link.startswith(("https://", "#")) for link in links)
    docs = {link.split("#", 1)[0] for link in links if "/aabiro/repofiles/blob/" in link and "/docs/" in link}
    assert docs == {release + f"docs/{name}.md" for name in ("agents", "arbiter", "copilot", "settings")}
    assert release + "action.yml" in links
    assert all(release + "docs/settings.md" in example for example in (FIRST, EXAMPLE))
    assert f"This guide covers repofiles {__version__}." in text
    assert re.findall(r"repofiles==([\d.]+)", text) == [__version__]
    assert re.findall(r"repofiles\[arbiter\]==([\d.]+)", text) == [__version__]
    assert all(f"`{tool} install repofiles`" in text for tool in ("uv tool", "pipx", "python -m pip"))
    assert "https://github.com/aabiro/repofiles/releases/latest" in links and "https://pypi.org/project/repofiles/" in links
