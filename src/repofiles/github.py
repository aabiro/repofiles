"""Compare a repo's settings on GitHub with its profile, and change them only when told to.

It never changes the repository name, visibility, archive switch or default branch. A ruleset update replaces its policy."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from repofiles.profile import Profile
from repofiles.schema import Mistake

Api = Callable[[str, str, Any], tuple[int, Any]]
OURS = "repofiles: "
ADMIN = 5  # GitHub's number for the repository admin role
UPDATE = {"parameters": {"update_allows_fetch_and_merge": False}}  # what an update rule is when nothing else was said


def gh(method: str, path: str, body: Any = None) -> tuple[int, Any]:
    """Through the GitHub CLI, so this tool never sees your token."""
    cmd = ["gh", "api", "-i", "-X", method, "-H", "Accept: application/vnd.github+json", path]
    if body is not None:
        cmd += ["--input", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, input=json.dumps(body) if body is not None else None, timeout=30)
    except FileNotFoundError:
        raise Mistake("This part uses the GitHub CLI. Get it from https://cli.github.com, then run: gh auth login") from None
    except subprocess.TimeoutExpired:
        raise Mistake("GitHub request timed out after 30 seconds. Check the connection and compare again") from None
    except (OSError, UnicodeError):
        raise Mistake("Cannot read the GitHub response. Check the connection and compare again") from None
    head, _, rest = r.stdout.replace("\r\n", "\n").partition("\n\n")
    parts = head.split()
    if len(parts) < 2 or not parts[0].startswith("HTTP/") or not parts[1].isdigit():
        raise Mistake("GitHub did not answer. Check the connection and `gh auth status`")
    try:
        data = json.loads(rest) if rest.strip() else None
    except ValueError:
        data = None
    status = int(parts[1])
    if r.returncode and 200 <= status < 300:
        raise Mistake("The GitHub CLI failed while reading the response. Inspect GitHub before retrying")
    if method == "GET" and any(h.lower().startswith("link:") and 'rel="next"' in h.lower() for h in head.splitlines()):
        if not isinstance(data, list) or len(data) != 100:
            raise Mistake("GitHub returned an incomplete page. Compare again before making changes")
    return status, data


@dataclass
class Change:
    said: str
    method: str
    path: str
    body: Any = None
    before: Any = None


def ruleset(name: str, r: dict[str, Any], default: str) -> dict[str, Any]:
    target = r.get("target", "branch")
    if target not in ("branch", "tag"):
        raise Mistake(f"github.rulesets.{name}.target is branch or tag")
    place = "refs/heads/" if target == "branch" else "refs/tags/"
    include = ["~DEFAULT_BRANCH" if m == "default" else "~ALL" if m == "all" else m if m.startswith("refs/") else place + m for m in r.get("match", ["default"] if target == "branch" else ["all"])]
    rules: list[dict[str, Any]] = []
    for key, kind in (
        ("block_create", "creation"),
        ("block_update", "update"),
        ("block_delete", "deletion"),
        ("block_force_push", "non_fast_forward"),
        ("linear", "required_linear_history"),
        ("signed", "required_signatures"),
    ):
        if r.get(key):
            rules.append({"type": kind} | (UPDATE if kind == "update" else {}))
    if r.get("pull_request") or r.get("approvals"):
        want: dict[str, Any] = {
            "required_approving_review_count": int(r.get("approvals", 0)),
            "dismiss_stale_reviews_on_push": r.get("fresh_approvals", False),
            "require_code_owner_review": r.get("code_owners", False),
            "require_last_push_approval": r.get("last_push_approval", False),
            "required_review_thread_resolution": r.get("threads_resolved", False),
        }
        if r.get("merge_methods"):
            want["allowed_merge_methods"] = r["merge_methods"]
        rules.append({"type": "pull_request", "parameters": want})
    if r.get("status_checks"):
        rules.append(
            {
                "type": "required_status_checks",
                "parameters": {"strict_required_status_checks_policy": r.get("up_to_date", False), "required_status_checks": [{"context": c} for c in r["status_checks"]]},
            }
        )
    return {
        "name": OURS + name,
        "target": target,
        "enforcement": "active" if r.get("on", True) else "disabled",
        "conditions": {"ref_name": {"include": include, "exclude": []}},
        "rules": rules,
        "bypass_actors": [{"actor_id": ADMIN, "actor_type": "RepositoryRole", "bypass_mode": "always"}] if r.get("admins_bypass") else [],
    }


def same(want: Any, have: Any) -> bool:
    """Everything we ask for is there. GitHub adds fields of its own, and those don't count."""
    if isinstance(want, dict):
        return isinstance(have, dict) and all(k in have and same(v, have[k]) for k, v in want.items())
    if isinstance(want, list):
        if not isinstance(have, list) or len(want) != len(have):
            return False
        left = list(have)
        for w in want:
            hit = next((h for h in left if same(w, h)), None)
            if hit is None:
                return False
            left.remove(hit)
        return True
    return want == have


def _collection(api: Api, path: str, kind: str, notes: list[str]) -> dict[str, dict]:
    """Read the whole collection. Never infer absence from a failed or partial page."""
    found: dict[str, dict] = {}
    ids: set[int] = set()
    page = 1
    while True:
        suffix = f"&page={page}" if page > 1 else ""
        code, rows = api("GET", path + suffix, None)
        if code != 200 or not isinstance(rows, list) or len(rows) > 100:
            hint = " Check permissions and ruleset availability for private repositories on the free plan." if code == 403 and kind == "rulesets" else ""
            notes.append(f"Cannot verify {kind} page {page} (HTTP {code}).{hint}")
            return {}
        for row in rows:
            name = row.get("name") if isinstance(row, dict) else None
            if not isinstance(name, str) or not name:
                notes.append(f"Incomplete {kind} entry on page {page}")
                return {}
            key = name.lower() if kind == "labels" else name
            if key in found:
                notes.append(f"Repeated {kind} entry on page {page}. Read the complete list again")
                return {}
            if kind == "rulesets":
                ident = row.get("id")
                if type(ident) is not int or ident <= 0 or ident in ids:
                    notes.append(f"Missing or repeated ruleset ID on page {page}")
                    return {}
                ids.add(ident)
            elif not isinstance(row.get("color"), str) or not row["color"] or "description" not in row or not isinstance(row["description"], str | None):
                notes.append(f"Incomplete label on page {page}")
                return {}
            found[key] = row
        if len(rows) < 100:
            return found
        page += 1


def _read_ruleset(data: Any, ident: int, name: str) -> dict | None:
    """A hidden bypass list is unknown. A replacement needs the actual policy."""
    if not isinstance(data, dict) or data.get("id") != ident or type(data.get("id")) is not int or data.get("name") != name:
        return None
    if data.get("target") not in ("branch", "tag") or data.get("enforcement") not in ("active", "disabled", "evaluate"):
        return None
    conditions = data.get("conditions")
    refs = conditions.get("ref_name") if isinstance(conditions, dict) else None
    if not isinstance(refs, dict) or any(not isinstance(refs.get(k), list) or not all(isinstance(v, str) for v in refs[k]) for k in ("include", "exclude")):
        return None
    rules, actors = data.get("rules"), data.get("bypass_actors")
    if not isinstance(rules, list) or any(not isinstance(item, dict) or not isinstance(item.get("type"), str) or not item["type"] for item in rules):
        return None
    if not isinstance(actors, list) or any(not isinstance(item, dict) or not item.get("actor_type") or not item.get("bypass_mode") for item in actors):
        return None
    # GitHub returns an update rule without its default parameters.
    clean = {k: data[k] for k in ("name", "target", "enforcement", "conditions", "bypass_actors")}
    return clean | {"rules": [UPDATE | rule if rule["type"] == "update" else rule for rule in rules]}


def _security_state(key: str, code: int, data: Any) -> bool | None:
    """A 404 means off only on the two endpoints with that documented contract."""
    if code == 404 and key in ("dependabot_alerts", "dependabot_fixes"):
        return False
    if key == "dependabot_alerts":
        return True if code == 204 else None
    if code == 200 and isinstance(data, dict) and isinstance(data.get("enabled"), bool):
        return data["enabled"]
    return None


def plan(p: Profile, slug: str, api: Api = gh) -> tuple[list[Change], list[str]]:
    """Return a complete plan or just the reasons verification was incomplete."""
    at, out, notes = f"repos/{slug}", [], []
    code, now = api("GET", at, None)
    if code != 200 or not isinstance(now, dict):
        raise Mistake(f"Can't read {slug} on GitHub ({code}). Check the name, and that `gh auth status` is you")

    if not isinstance(now.get("full_name"), str) or now["full_name"].lower() != slug.lower():
        raise Mistake("Cannot verify GitHub repository identity. Check the target before making changes")
    requested = p.get("github.repo", {})
    for key, value in requested.items():
        if key not in now or (type(now[key]) is not type(value) and not (now[key] is None and key in ("homepage", "description"))):
            notes.append(f"Cannot verify repository field {key}. Check permissions")
    diff = {k: v for k, v in requested.items() if k in now and now[k] != v}
    if diff:
        out.append(Change("Settings: " + ", ".join(f"{k} {json.dumps(now[k])} -> {json.dumps(v)}" for k, v in diff.items()), "PATCH", at, diff, {k: now[k] for k in diff}))

    topics = p.get("github.topics")
    if topics is not None:
        have = now.get("topics")
        if not isinstance(have, list) or not all(isinstance(topic, str) for topic in have):
            notes.append("Cannot verify existing topics")
        elif new := sorted(set(topics) - set(have)):
            out.append(Change("Topics: add " + ", ".join(new), "PUT", f"{at}/topics", {"names": sorted(set(topics) | set(have))}, sorted(have)))

    security = p.get("github.security", {})
    have = now.get("security_and_analysis")
    wrong, previous = {}, {}
    for key in ("secret_scanning", "secret_scanning_push_protection"):
        if key not in security:
            continue
        setting = have.get(key) if isinstance(have, dict) else None
        status = setting.get("status") if isinstance(setting, dict) else None
        if status not in ("enabled", "disabled"):
            notes.append(f"Cannot verify {key}. Check permissions")
        elif (status == "enabled") != security[key]:
            previous[key] = status
            wrong[key] = {"status": "enabled" if security[key] else "disabled"}
    if wrong:
        out.append(Change("Security: " + ", ".join(f"{k} {v['status']}" for k, v in wrong.items()), "PATCH", at, {"security_and_analysis": wrong}, previous))
    for key, path in (("dependabot_alerts", "vulnerability-alerts"), ("dependabot_fixes", "automated-security-fixes"), ("private_vulnerability_reporting", "private-vulnerability-reporting")):
        if key not in security:
            continue
        code, d = api("GET", f"{at}/{path}", None)
        on = _security_state(key, code, d)
        if on is None:
            notes.append(f"Cannot verify {key} (HTTP {code})")
            continue
        if on != security[key]:
            out.append(Change(f"Security: {key} {'on' if security[key] else 'off'}", "PUT" if security[key] else "DELETE", f"{at}/{path}"))

    actions = p.get("github.actions", {})
    for path, keys in (
        ("actions/permissions", ("enabled", "allowed_actions", "sha_pinning_required")),
        ("actions/permissions/workflow", ("default_workflow_permissions", "can_approve_pull_request_reviews")),
    ):
        want = {k: actions[k] for k in keys if k in actions}
        if not want:
            continue
        code, d = api("GET", f"{at}/{path}", None)
        if code != 200 or not isinstance(d, dict) or any(not isinstance(d.get(k), str if k in ("allowed_actions", "default_workflow_permissions") else bool) for k in keys):
            notes.append(f"Cannot verify {path} (HTTP {code}). Check permissions")
        elif not same(want, d):
            before = {k: d[k] for k in keys}
            body = before | want
            out.append(Change("Actions: " + ", ".join(f"{k} {json.dumps(v)}" for k, v in want.items() if d[k] != v), "PUT", f"{at}/{path}", body, before))

    if p.get("github.labels"):
        old = _collection(api, f"{at}/labels?per_page=100", "labels", notes)
        for name, v in p.get("github.labels").items():
            want = {"color": v.get("color", "ededed").lstrip("#").lower(), "description": v.get("about", "")}
            was = old.get(name.lower())
            if was is None:
                out.append(Change(f"Label: add {name}", "POST", f"{at}/labels", {"name": name} | want))
            else:
                before = {"color": was["color"].lower(), "description": was["description"] or ""}
                if before != want:
                    out.append(Change(f"Label: update {name}", "PATCH", f"{at}/labels/{_quote(was['name'])}", want, before))

    if p.get("github.rulesets"):
        listed = _collection(api, f"{at}/rulesets?per_page=100&includes_parents=false", "rulesets", notes)
        for name, r in p.get("github.rulesets").items():
            body = ruleset(name, r, p.get("git.default_branch", "main"))
            if body["name"] not in listed:
                out.append(Change(f"Ruleset: add {name} ({_tell(body)})", "POST", f"{at}/rulesets", body))
                continue
            ident = listed[body["name"]]["id"]
            path = f"{at}/rulesets/{ident}"
            code, data = api("GET", path, None)
            was = _read_ruleset(data, ident, body["name"]) if code == 200 else None
            if was is None:
                notes.append(f"Cannot verify ruleset {name} including its bypass list (HTTP {code}). Check access and try again")
            elif not same(body, was):
                out.append(Change(f"Ruleset: update {name} ({_tell(was)} -> {_tell(body)})", "PUT", path, body, was))

    # All settings are one plan. An incomplete read invalidates even unrelated changes.
    return ([], notes) if notes else (out, [])


def _tell(body: dict[str, Any]) -> str:
    return ", ".join(r["type"].replace("_", " ") for r in body["rules"]) or "no rules"


def _quote(text: str) -> str:
    from urllib.parse import quote

    return quote(text, safe="")


def carry_out(changes: list[Change], api: Api = gh) -> list[str]:
    """Stop at the first unsuccessful write. Never automatically retry an uncertain change."""
    for index, change in enumerate(changes):
        target = f"{change.method} {change.path}"
        try:
            code, data = api(change.method, change.path, change.body)
        except (Mistake, OSError, UnicodeError, subprocess.TimeoutExpired, KeyboardInterrupt):
            problem = "Connection or command interrupted. The result is unconfirmed"
        else:
            if code in (200, 201, 204):
                continue
            if 400 <= code < 500 and code not in (408, 429):
                why = data.get("message", "") if isinstance(data, dict) else ""
                problem = f"GitHub refused this request (HTTP {code} {why})"
            else:
                problem = f"HTTP {code}. The result is unconfirmed"
        message = f"{target}. {problem}. Inspect GitHub and run `repofiles github` before retrying"
        return [message, *(f"{later.method} {later.path} was not attempted" for later in changes[index + 1 :])]
    return []
