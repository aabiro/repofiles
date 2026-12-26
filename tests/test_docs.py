import re
import runpy
from pathlib import Path

from repofiles.cli import parser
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
