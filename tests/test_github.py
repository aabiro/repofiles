"""Against a pretend GitHub that keeps what it is told."""

import copy
import subprocess

import pytest

from repofiles import arbiter, github
from repofiles.cli import main
from repofiles.github import carry_out, plan, ruleset, same
from repofiles.profile import load
from repofiles.schema import Mistake


class Pretend:
    def __init__(self, **over):
        self.repo = {
            "full_name": "me/site",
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
            "security_and_analysis": {"secret_scanning": {"status": "disabled"}, "secret_scanning_push_protection": {"status": "disabled"}},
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
            return 200, self.rules[i] | {"id": i}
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


def existing():
    return ruleset("main", {"block_delete": True}, "main") | {"id": 1}


def substitute(hub, target, response):
    def api(method, path, body):
        relative = path.removeprefix("repos/me/site/").split("?")[0]
        if method == "GET" and relative == target:
            return response
        return hub(method, path, body)

    return api


@pytest.mark.parametrize("resource", ["labels", "rulesets", "rulesets/1"])
@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_unreadable_collections_and_rules_cancel_every_change(resource, status):
    hub = Pretend()
    hub.rules[1] = existing()
    api = substitute(hub, resource, (status, {"message": "private response"}))
    changes, notes = plan(load(["open-source"]), "me/site", api)
    assert changes == [] and notes and not hub.calls
    assert str(status) in " ".join(notes) and "private response" not in " ".join(notes)


@pytest.mark.parametrize(
    ("target", "data"),
    [
        ("labels", None),
        ("labels", {}),
        ("labels", [{"name": "Help wanted"}]),
        ("labels", [{"name": "x", "color": None, "description": None}]),
        ("rulesets", None),
        ("rulesets", {}),
        ("rulesets", [{"id": True, "name": "repofiles: main"}]),
        ("rulesets", [{"id": 1, "name": "a"}, {"id": 1, "name": "b"}]),
        ("rulesets/1", None),
        ("rulesets/1", {}),
        ("rulesets/1", existing() | {"id": 2}),
        ("rulesets/1", existing() | {"name": "different"}),
        ("rulesets/1", existing() | {"rules": [None]}),
        ("rulesets/1", existing() | {"conditions": {}}),
        ("rulesets/1", existing() | {"bypass_actors": None}),
        ("rulesets/1", {k: v for k, v in existing().items() if k != "bypass_actors"}),
        ("actions/permissions/workflow", None),
        ("actions/permissions/workflow", {"default_workflow_permissions": "read"}),
        ("private-vulnerability-reporting", {}),
        ("automated-security-fixes", {"enabled": "false"}),
    ],
)
def test_incomplete_success_responses_never_produce_a_write(target, data):
    hub = Pretend()
    hub.rules[1] = existing()
    changes, notes = plan(load(["open-source"]), "me/site", substitute(hub, target, (200, data)))
    assert changes == [] and notes and not hub.calls


@pytest.mark.parametrize("name", ["topics", "has_issues", "secret_scanning_push_protection"])
def test_no_guesses_for_omitted_repository_fields(name, profile_of):
    hub = Pretend()
    scope = hub.repo["security_and_analysis"] if name.startswith("secret") else hub.repo
    scope.pop(name)
    p = profile_of('extends = ["open-source"]\n[github]\ntopics = ["new"]')
    changes, notes = plan(p, "me/site", hub)
    assert changes == [] and notes and not hub.calls


@pytest.mark.parametrize("entity", ["rulesets", "labels"])
@pytest.mark.parametrize("page_two", ["available", "inaccessible", "repeated"])
def test_full_page_never_means_the_wanted_item_is_absent(profile_of, entity, page_two):
    hub = Pretend()
    hub.rules[1] = existing()
    p = profile_of('[github.labels]\n"help wanted" = { color = "ffffff" }\n[github.rulesets.main]\nblock_delete = true')
    seen = []

    def pages(method, path, body):
        assert method == "GET"
        if path.startswith(f"repos/me/site/{entity}?"):
            seen.append(path)
            assert len(seen) <= 2
            if len(seen) == 2:
                assert "&page=2" in path
                if page_two == "inaccessible":
                    return 500, {}
                if page_two == "available":
                    return hub(method, path, body)
            return 200, [{"id": i + 2, "name": f"choice-{i}", "color": "eeeeee", "description": ""} for i in range(100)]
        return hub(method, path, body)

    changes, notes = plan(p, "me/site", pages)
    assert len(seen) == 2 and changes == []
    assert bool(notes) == (page_two != "available")


@pytest.mark.parametrize("guarded", [False, True])
@pytest.mark.parametrize("flags", [[], ["--apply"], ["--apply", "--yes"]])
@pytest.mark.parametrize("resource", ["labels", "rulesets/1"])
def test_cli_stops_before_asking_or_writing_when_read_fails(profile_of, folder, monkeypatch, capsys, guarded, flags, resource):
    hub = Pretend()
    hub.rules[1] = existing()
    api = substitute(hub, resource, (403, {}))
    profile_of('extends = ["open-source"]\n' + ('[arbiter]\nmethod = "webauthn"' if guarded else ""))
    monkeypatch.chdir(folder)
    assert main(["use", "mine"]) == 0
    monkeypatch.setattr(github, "plan", lambda p, slug: plan(p, slug, api))
    monkeypatch.setattr(github, "carry_out", lambda changes: pytest.fail("incomplete plan reached a write"))
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("incomplete plan reached a prompt"))
    monkeypatch.setattr(arbiter, "approve", lambda *_: pytest.fail("incomplete plan reached the owner"))
    assert main(["github", "--name", "me/site", *flags]) == 2
    output = capsys.readouterr()
    assert "403" in output.out and "incomplete" in output.err and "Nothing to change" not in output.out and not hub.calls


@pytest.mark.parametrize("flags", [[], ["--yes"]])
@pytest.mark.parametrize("second", ["lost access", "changed rule", "stable"])
def test_recheck_before_ordinary_github_write(profile_of, folder, monkeypatch, flags, second):
    hub = Pretend()
    hub.rules[1] = existing()
    profile_of("[github.rulesets.main]\nblock_force_push = true")
    monkeypatch.chdir(folder)
    assert main(["use", "mine"]) == 0
    reads = []

    def api(method, path, body):
        if method == "GET" and path.endswith("/rulesets/1"):
            reads.append(path)
            if len(reads) == 2:
                if second == "lost access":
                    return 500, {}
                if second == "changed rule":
                    return 200, existing() | {"rules": [{"type": "required_signatures"}]}
        return hub(method, path, body)

    monkeypatch.setattr(github, "plan", lambda p, slug: plan(p, slug, api))
    monkeypatch.setattr(github, "carry_out", lambda changes: carry_out(changes, api))
    monkeypatch.setattr("builtins.input", lambda *_: "yes")
    assert main(["github", "--name", "me/site", "--apply", *flags]) == (0 if second == "stable" else 2)
    assert len(reads) == 2 and hub.calls == ([("PUT", "repos/me/site/rulesets/1")] if second == "stable" else [])


@pytest.mark.parametrize("failure", ["timeout", "offline", "broken response", "interrupted read", "short page"])
def test_transport_failure_before_writing(profile_of, folder, monkeypatch, capsys, failure):
    profile_of('[github.labels]\nissue = { color = "ffee00" }')
    monkeypatch.chdir(folder)
    assert main(["use", "mine"]) == 0
    real = subprocess.run
    requests = []

    def simulate(cmd, **kwargs):
        if cmd[0] != "gh":
            return real(cmd, **kwargs)
        requests.append(cmd[cmd.index("-X") + 1])
        assert requests[-1] == "GET"
        assert 0 < kwargs["timeout"] <= 30
        if len(requests) == 1:
            return subprocess.CompletedProcess(cmd, 0, 'HTTP/2.0 200 OK\r\n\r\n{"full_name":"me/site"}', "")
        if failure == "timeout":
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
        if failure == "offline":
            raise OSError("private network error")
        if failure == "broken response":
            return subprocess.CompletedProcess(cmd, 1, "", "private network error")
        if failure == "short page":
            return subprocess.CompletedProcess(cmd, 0, 'HTTP/2.0 200 OK\nLink: <next>; rel="next"\n\n[]', "")
        return subprocess.CompletedProcess(cmd, 1, "HTTP/2.0 200 OK\n\n[]", "private network error")

    monkeypatch.setattr(subprocess, "run", simulate)
    assert main(["github", "--name", "me/site", "--apply", "--yes"]) == 2
    out = capsys.readouterr()
    assert requests == ["GET", "GET"] and "private network error" not in out.err and "Nothing to change" not in out.out


@pytest.mark.parametrize("error", [Mistake("no reply"), TimeoutError(), ConnectionError(), subprocess.TimeoutExpired("gh", 1), KeyboardInterrupt(), 202, 408, 429, 500, 503])
def test_lost_write_response_stops_later_requests_without_retry(error):
    work = [github.Change(f"Change {i}", "PUT", f"repos/me/site/rulesets/{i}", {}) for i in (1, 2, 3)]
    called = []

    def apply(method, path, body):
        called.append(path)
        if len(called) == 1:
            return 200, {}
        if isinstance(error, int):
            return error, {}
        raise error

    bad = carry_out(work, apply)
    assert called == [c.path for c in work[:2]]
    assert len(bad) == 2 and "rulesets/2" in bad[0] and "repofiles github" in bad[0]
    assert "not attempted" in bad[1] and "rulesets/3" in bad[1]


@pytest.mark.parametrize("slug", [None, "somebody/else", "me/other"])
def test_unconfirmed_repository_blocks_changes(slug):
    hub = Pretend(full_name=slug)
    with pytest.raises(Mistake, match="repository identity"):
        plan(load(["solo"]), "me/site", hub)
    assert not hub.calls


def test_write_is_never_replayed_when_response_is_lost(profile_of, folder, monkeypatch, capsys):
    profile_of('[github.repo]\nhas_issues = false\n[github.labels]\nissue = { color = "ffee00" }')
    monkeypatch.chdir(folder)
    assert main(["use", "mine"]) == 0
    hub = Pretend()
    monkeypatch.setattr(github, "plan", lambda p, slug: plan(p, slug, hub))

    def lost(method, path, body):
        hub(method, path, body)
        raise ConnectionError

    monkeypatch.setattr(github, "carry_out", lambda changes: carry_out(changes, lost))
    assert main(["github", "--name", "me/site", "--apply", "--yes"]) != 0
    out = capsys.readouterr()
    assert "unconfirmed" in out.out and "not attempted" in out.out and "Done:" not in out.out
    assert hub.calls == [("PATCH", "repos/me/site")] and hub.repo["has_issues"] is False
    assert main(["github", "--name", "me/site"]) == 1
    again = capsys.readouterr()
    assert "has_issues" not in again.out and "Label: add issue" in again.out
    assert hub.calls == [("PATCH", "repos/me/site")]
