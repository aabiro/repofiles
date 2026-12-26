"""Compare a repo's settings on GitHub with its profile, and change them only when told to.

It never touches the name, visibility, archive switch or main branch, and never deletes a label or a rule."""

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
        r = subprocess.run(cmd, capture_output=True, text=True, input=json.dumps(body) if body is not None else None)
    except FileNotFoundError:
        raise Mistake("This part uses the GitHub CLI. Get it from https://cli.github.com, then run: gh auth login") from None
    head, _, rest = r.stdout.replace("\r\n", "\n").partition("\n\n")
    parts = head.split()
    if len(parts) < 2 or not parts[1].isdigit():
        raise Mistake("GitHub didn't answer: " + (r.stderr.strip().splitlines() or ["is `gh auth login` done?"])[0])
    try:
        data = json.loads(rest) if rest.strip() else None
    except ValueError:
        data = None
    return int(parts[1]), data


@dataclass
class Change:
    said: str
    method: str
    path: str
    body: Any = None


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


def plan(p: Profile, slug: str, api: Api = gh) -> tuple[list[Change], list[str]]:
    """(what would change, what couldn't be checked)."""
    at, out, notes = f"repos/{slug}", [], []
    code, now = api("GET", at, None)
    if code != 200 or not isinstance(now, dict):
        raise Mistake(f"Can't read {slug} on GitHub ({code}). Check the name, and that `gh auth status` is you")

    diff = {k: v for k, v in p.get("github.repo", {}).items() if now.get(k) != v}
    unseen = {k for k in diff if k not in now}
    if unseen:
        notes.append(f"GitHub didn't show {', '.join(sorted(unseen))}. You may need admin rights")
    if diff := {k: v for k, v in diff.items() if k not in unseen}:
        out.append(Change("Settings: " + ", ".join(f"{k} {json.dumps(now.get(k))} -> {json.dumps(v)}" for k, v in diff.items()), "PATCH", at, diff))

    topics = p.get("github.topics")
    if topics is not None and set(topics) - set(now.get("topics", [])):
        every = sorted(set(topics) | set(now.get("topics", [])))
        out.append(Change("Topics: add " + ", ".join(sorted(set(topics) - set(now.get("topics", [])))), "PUT", f"{at}/topics", {"names": every}))

    security = p.get("github.security", {})
    have = now.get("security_and_analysis") or {}
    scan = {k: security[k] for k in ("secret_scanning", "secret_scanning_push_protection") if k in security}
    wrong = {k: {"status": "enabled" if v else "disabled"} for k, v in scan.items() if (have.get(k) or {}).get("status") != ("enabled" if v else "disabled")}
    if wrong and not have:
        notes.append("GitHub didn't show the secret scanning settings. Private repos may need a paid plan")
    elif wrong:
        out.append(Change("Security: " + ", ".join(f"{k} {v['status']}" for k, v in wrong.items()), "PATCH", at, {"security_and_analysis": wrong}))
    for key, path in (("dependabot_alerts", "vulnerability-alerts"), ("dependabot_fixes", "automated-security-fixes"), ("private_vulnerability_reporting", "private-vulnerability-reporting")):
        if key not in security:
            continue
        code, d = api("GET", f"{at}/{path}", None)
        if code not in (200, 204, 404):
            notes.append(f"Couldn't check {key} ({code})")
            continue
        on = code == 204 or (code == 200 and bool((d or {}).get("enabled")))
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
        if code != 200:
            notes.append(f"Couldn't check the Actions settings ({code}). You need admin rights")
        elif not same(want, d):
            body = {k: d[k] for k in keys if k in d} | want
            out.append(Change("Actions: " + ", ".join(f"{k} {json.dumps(v)}" for k, v in want.items() if d.get(k) != v), "PUT", f"{at}/{path}", body))

    if p.get("github.labels"):
        code, d = api("GET", f"{at}/labels?per_page=100", None)
        old = {x["name"].lower(): x for x in d or []} if code == 200 else {}
        for name, v in p.get("github.labels").items():
            want = {"color": v.get("color", "ededed").lstrip("#").lower(), "description": v.get("about", "")}
            was = old.get(name.lower())
            if not was:
                out.append(Change(f"Label: add {name}", "POST", f"{at}/labels", {"name": name} | want))
            elif {"color": was.get("color", "").lower(), "description": was.get("description") or ""} != want:
                out.append(Change(f"Label: update {name}", "PATCH", f"{at}/labels/{_quote(was['name'])}", want))

    if p.get("github.rulesets"):
        code, d = api("GET", f"{at}/rulesets?per_page=100&includes_parents=false", None)
        if code == 403:
            notes.append("GitHub doesn't offer rulesets for private repos on the free plan. The Git hooks still guard your own pushes")
        elif code != 200:
            notes.append(f"Couldn't check the rulesets ({code})")
        else:
            ids = {x["name"]: x["id"] for x in d or []}
            for name, r in p.get("github.rulesets").items():
                body = ruleset(name, r, p.get("git.default_branch", "main"))
                if body["name"] not in ids:
                    out.append(Change(f"Ruleset: add {name} ({_tell(body)})", "POST", f"{at}/rulesets", body))
                    continue
                path = f"{at}/rulesets/{ids[body['name']]}"
                code, was = api("GET", path, None)
                if code == 200 and isinstance(was, dict) and "bypass_actors" not in was:
                    was = was | {"bypass_actors": body["bypass_actors"]}  # shown only to admins
                if code == 200 and isinstance(was, dict) and isinstance(was.get("rules"), list):
                    # GitHub sends an update rule back without its parameters, for branches and tags alike. That isn't a difference
                    was = was | {"rules": [UPDATE | r if isinstance(r, dict) and r.get("type") == "update" else r for r in was["rules"]]}
                if code != 200 or not same(body, was):
                    out.append(Change(f"Ruleset: update {name} ({_tell(body)})", "PUT", path, body))
    return out, notes


def _tell(body: dict[str, Any]) -> str:
    return ", ".join(r["type"].replace("_", " ") for r in body["rules"]) or "no rules"


def _quote(text: str) -> str:
    from urllib.parse import quote

    return quote(text, safe="")


def carry_out(changes: list[Change], api: Api = gh) -> list[str]:
    """Do them one by one. Returns what GitHub refused."""
    bad = []
    for c in changes:
        code, d = api(c.method, c.path, c.body)
        if code >= 300:
            why = d.get("message", "") if isinstance(d, dict) else ""
            bad.append(f"{c.said}: GitHub said {code} {why}".rstrip())
    return bad
