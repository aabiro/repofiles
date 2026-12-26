import pytest

from repofiles import profile
from repofiles.repo import remote_key
from repofiles.schema import Mistake


def test_every_starter_loads_alone_and_together():
    names = [n for n, _, _ in profile.listing()]
    assert {"base", "solo", "team", "open-source", "python", "node", "website", "strict"} <= set(names)
    for n in names:
        p = profile.load([n])
        for page in p.get("agents.rules", []):
            assert p.find("agents", f"{page}.md").read_text().strip()
        for source in p.get("files.copy", {}).values():
            assert p.find("files", source).is_file()
    assert profile.load(names).get("commits.signed") is True


def test_later_wins_lists_add_up_and_replace_starts_afresh(profile_of):
    p = profile_of('extends = ["conventional"]\n[commits]\ntypes = ["wow", "feat"]\nsubject_max = 50')
    assert p.get("commits.types").count("feat") == 1 and p.get("commits.types")[-1] == "wow"
    p = profile_of('extends = ["conventional"]\nreplace = ["commits.types"]\n[commits]\ntypes = ["wow"]')
    assert p.get("commits.types") == ["wow"]


def test_yours_can_build_on_a_starter_with_the_same_name(profile_of):
    p = profile_of('extends = ["base"]\n[files]\nmax_mb = 9', "base")
    assert p.get("files.max_mb") == 9 and p.get("secrets.scan") is True


def test_circles_and_typos_are_told_plainly(profile_of):
    profile_of("", "a")
    profile_of('extends = ["a"]', "b")
    with pytest.raises(Mistake, match="circle"):
        profile_of('extends = ["b"]', "a")
    with pytest.raises(Mistake, match="Did you mean 'commits.subject_max'"):
        profile_of("[commits]\nsubject_maximum = 3")
    with pytest.raises(Mistake, match="should be a yes/no"):
        profile_of('[secrets]\nscan = "yes"')
    with pytest.raises(Mistake, match="not a valid pattern"):
        profile_of('[branches]\nname = "("')
    with pytest.raises(Mistake, match="No profile called"):
        profile.load(["nope"])


@pytest.mark.parametrize("name", ["../x", "a/../../b", "/etc", "a/b/c", ""])
def test_a_profile_name_cannot_leave_its_folder(name):
    with pytest.raises(Mistake):
        profile.locate(name)


def test_a_profile_cannot_publish_or_rename_a_repo(profile_of):
    for key in ("visibility = 'public'", "private = false", "name = 'x'", "archived = true", "default_branch = 'x'"):
        with pytest.raises(Mistake, match="can't change"):
            profile_of(f"[github.repo]\n{key}")


def test_the_fingerprint_follows_every_byte(profile_of):
    text = 'extends = ["base"]\n[agents]\nrules = ["x"]'
    one = profile_of(text, files={"agents/x.md": "one"}).fingerprint
    assert profile_of(text, files={"agents/x.md": "one"}).fingerprint == one
    two = profile_of(text, files={"agents/x.md": "two"}).fingerprint
    assert len(one) == 64 and one != two
    assert profile.load(["base", "ci"]).fingerprint != profile.load(["ci", "base"]).fingerprint


def test_borrowed_profiles_need_a_yes_and_a_new_one_after_a_change(profile_of):
    profile_of('[checks.x]\nrun = "true"', "sam/profiles/web", root="from")
    p = profile.load(["sam/web"])
    assert p.borrowed and not profile.trusted(p)
    profile.trust(p)
    assert profile.trusted(p)
    profile_of('[checks.x]\nrun = "false"', "sam/profiles/web", root="from")
    assert not profile.trusted(profile.load(["sam/web"]))
    assert ("sam/web", "borrowed", "") in profile.listing()


def test_a_borrowed_profile_extends_its_neighbour_not_yours(profile_of):
    profile_of("[files]\nmax_mb = 1", "common")
    profile_of("[files]\nmax_mb = 2", "sam/profiles/common", root="from")
    profile_of('extends = ["common"]', "sam/profiles/web", root="from")
    assert profile.load(["sam/web"]).get("files.max_mb") == 2


def test_a_pack_carries_the_settings_and_the_fingerprint(tmp_path):
    p = profile.load(["team", "python"])
    f = tmp_path / "pack.json"
    f.write_text(profile.pack(p))
    q = profile.unpack(f)
    assert q.fingerprint == p.fingerprint and q.get("commits.types") == p.get("commits.types") and q.get("checks") == p.get("checks")
    f.write_text("{}")
    with pytest.raises(Mistake):
        profile.unpack(f)


@pytest.mark.parametrize(
    "url", ["git@github.com:me/site.git", "https://github.com/me/site", "https://GitHub.com/me/site.git/", "ssh://git@github.com/me/site.git", "https://me:token@github.com/me/site.git"]
)
def test_one_repo_has_one_name_however_it_was_cloned(url):
    assert remote_key(url) == "github.com/me/site"


def test_a_folder_is_not_a_remote():
    assert remote_key("/srv/git/site.git") == "" and remote_key("../site") == ""
