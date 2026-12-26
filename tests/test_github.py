"""Against a pretend GitHub that keeps what it is told."""

import copy

import pytest

from repofiles.github import carry_out, plan, ruleset, same
from repofiles.profile import load
from repofiles.schema import Mistake


class Pretend:
    def __init__(self, **over):
        self.repo = {
            "allow_merge_commit": True,
            "allow_squash_merge": True,
            "allow_rebase_merge": True,
            "allow_auto_merge": False,
            "allow_update_branch": False,
            "delete_branch_on_merge": False,
            "has_issues": True,
            "has_wiki": True,
            "squash_merge_commit_title": "COMMIT_OR_PR_TITLE",
            "squash_merge_commit_message": "COMMIT_MESSAGES",
            "topics": ["old"],
            "security_and_analysis": {"secret_scanning": {"status": "disabled"}},
        } | over
        self.on, self.labels, self.rules, self.calls = {}, [{"name": "Help Wanted", "color": "ffffff", "description": None}, {"name": "theirs", "color": "000000", "description": "x"}], {}, []
        self.actions = {
            "actions/permissions": {"enabled": True, "allowed_actions": "all", "sha_pinning_required": False},
            "actions/permissions/workflow": {"default_workflow_permissions": "write", "can_approve_pull_request_reviews": True},
        }
        self.free = False

    def __call__(self, method, path, body):
        if method != "GET":
            self.calls.append((method, path))
        at = path.removeprefix("repos/me/site").lstrip("/").split("?")[0]
        if at == "":
            if method == "PATCH":
                b = copy.deepcopy(body)
                self.repo["security_and_analysis"].update(b.pop("security_and_analysis", {}))
                self.repo.update(b)
            return 200, copy.deepcopy(self.repo)
        if at == "topics":
            self.repo["topics"] = body["names"]
            return 200, {}
        if at in ("vulnerability-alerts", "automated-security-fixes", "private-vulnerability-reporting"):
            if method == "GET":
                if at == "vulnerability-alerts":
                    return (204 if self.on.get(at) else 404), None
                return 200, {"enabled": self.on.get(at, False)}
            self.on[at] = method == "PUT"
            return 204, None
        if at in self.actions:
            if method == "PUT":
                self.actions[at] = body
            return 200, self.actions[at]
        if at == "labels":
            if method == "POST":
                self.labels.append(body)
                return 201, body
            return 200, self.labels
        if at.startswith("labels/"):
            name = at.removeprefix("labels/").replace("%20", " ")
            next(x for x in self.labels if x["name"] == name).update(body)
            return 200, {}
        if at == "rulesets":
            if self.free:
                return 403, {"message": "Upgrade"}
            if method == "POST":
                self.rules[len(self.rules) + 1] = kept(body) | {"source": "me/site"}
                return 201, {}
            return 200, [{"id": i, "name": r["name"]} for i, r in self.rules.items()]
        if at.startswith("rulesets/"):
            i = int(at.split("/")[1])
            if method == "PUT":
                self.rules[i] = kept(body)
            return 200, self.rules[i]
        raise AssertionError(path)


def kept(body):
    """Real GitHub sends an update rule back without its parameters, for branches and tags alike."""
    return body | {"rules": [{k: v for k, v in r.items() if (r["type"], k) != ("update", "parameters")} for r in body["rules"]]}


@pytest.mark.parametrize("names", [["solo"], ["team"], ["open-source"], ["team", "strict"]])
def test_once_applied_there_is_nothing_left(names):
    hub, p = Pretend(), load(names)
    changes, notes = plan(p, "me/site", hub)
    assert changes and not hub.calls and not notes  # looking changes nothing
    assert carry_out(changes, hub) == []
    assert plan(p, "me/site", hub) == ([], [])
    assert "theirs" in [x["name"] for x in hub.labels] and "DELETE" not in [m for m, _ in hub.calls]


def test_a_branch_that_blocks_updates_settles_too(profile_of):
    hub, p = Pretend(), profile_of('[github.rulesets.frozen]\nmatch = ["frozen/*"]\nblock_update = true')
    changes, _ = plan(p, "me/site", hub)
    assert carry_out(changes, hub) == [] and plan(p, "me/site", hub) == ([], [])


def test_what_is_there_already_is_kept(profile_of):
    hub = Pretend()
    changes, _ = plan(profile_of('[github]\ntopics = ["new"]\n[github.labels]\n"help wanted" = { color = "#008672", about = "Yes" }'), "me/site", hub)
    carry_out(changes, hub)
    assert hub.repo["topics"] == ["new", "old"] and hub.labels[0] == {"name": "Help Wanted", "color": "008672", "description": "Yes"}


def test_free_private_repos_get_a_note_not_a_crash():
    hub = Pretend()
    hub.free = True
    _, notes = plan(load(["solo"]), "me/site", hub)
    assert "free plan" in notes[0]


def test_a_refusal_is_reported():
    hub = Pretend()
    changes, _ = plan(load(["solo"]), "me/site", hub)
    bad = carry_out(changes, lambda *a: (422, {"message": "No"}))
    assert len(bad) == len(changes) and "422 No" in bad[0]
    with pytest.raises(Mistake, match="Can't read"):
        plan(load(["solo"]), "me/site", lambda *a: (404, None))


def test_ruleset_shape():
    r = ruleset("main", load(["team"]).get("github.rulesets")["main"], "main")
    assert r["conditions"]["ref_name"]["include"] == ["~DEFAULT_BRANCH"] and r["enforcement"] == "active" and r["bypass_actors"] == []
    pull = next(x for x in r["rules"] if x["type"] == "pull_request")["parameters"]
    assert pull["required_approving_review_count"] == 1 and pull["allowed_merge_methods"] == ["squash"]
    assert {x["type"] for x in r["rules"]} == {"pull_request", "required_linear_history", "non_fast_forward", "deletion"}


def test_same_ignores_what_github_adds():
    assert same({"a": [{"b": 1}]}, {"a": [{"b": 1, "c": 2}], "d": 3}) and not same([1], [1, 2]) and not same({"a": 1}, {})
