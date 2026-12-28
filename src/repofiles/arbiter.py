"""One fresh human decision for one exact operation. No permanently running service and no reusable grants."""

from __future__ import annotations

import os
import secrets
import socket
import stat
import time
from collections.abc import Callable
from pathlib import Path

from repofiles import passkey, profile, safeio
from repofiles.passkey import Verifier, canonical, fingerprint, unique
from repofiles.profile import Profile
from repofiles.repo import Repo
from repofiles.schema import Mistake

TIMEOUT = 120
MAXIMUM = 512 * 1024
DECLINED = "Arbiter refused this action. Nothing was approved. Start a fresh request and review it in the trusted terminal"
OPERATIONS = (
    "Apply repository settings",
    "Change GitHub settings",
    "Agent file operation",
    "Run project checks",
    "Push Git references",
    "Prepare a commit",
    "Write rules pack",
    "Change selected profile",
)


def remaining(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise Mistake("Approval timed out. Nothing was approved")
    return left


def directory(*, create: bool = False) -> Path:
    """The owner controls this path outside all checkouts and shared profiles."""
    if os.name != "posix" or not hasattr(socket, "AF_UNIX"):
        raise Mistake("Verified approval needs a POSIX host with Unix sockets. Refusing this action")
    path = Path(os.environ.get("REPOFILES_ARBITER_HOME") or Path.home() / ".config" / "repofiles-arbiter")
    if not path.is_absolute() or path.resolve() != path or path.is_relative_to(profile.home().resolve()) or path.is_relative_to((Path.home() / ".repofiles").resolve()):
        raise Mistake("Use a separate absolute, unlinked directory for REPOFILES_ARBITER_HOME")
    if any((parent / ".git").exists() for parent in (path, *path.parents)):
        raise Mistake("The arbiter directory must be outside Git repositories")
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.is_dir():
        raise Mistake("No trusted arbiter directory. The owner must enroll a passkey first")
    secure(path)
    return path


def secure(path: Path) -> None:
    info = path.lstat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077 or stat.S_ISLNK(info.st_mode):
        raise Mistake("Arbiter state must be private and owned by this user")


def owner() -> dict:
    file = directory() / "owner.json"
    if not safeio.ordinary(file):
        raise Mistake("No passkey enrolled. The owner must enroll on a trusted device first")
    secure(file)
    try:
        if file.stat().st_size > 65536:
            raise ValueError
        record = unique(file.read_bytes())
        if not Verifier(record).credentials:
            raise ValueError
        return record
    except (ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError, AttributeError):
        raise Mistake("Cannot validate the enrolled public credential. No action was authorized") from None


def channel() -> Path:
    return directory() / "request.sock"


def validate_request(value: dict, pinned: str) -> None:
    if set(value) != {"version", "nonce", "owner", "expires", "operation", "context", "details"} or type(value["version"]) is not int or value["version"] != 1:
        raise ValueError("Invalid request")
    nonce = value["nonce"]
    if value["owner"] != pinned or not isinstance(nonce, str) or len(nonce) != 64 or len(bytes.fromhex(nonce)) != 32:
        raise ValueError("Invalid identity")
    if type(value["expires"]) is not int or not 0 < value["expires"] - time.time() <= TIMEOUT + 1:
        raise ValueError("Expired request")
    if value["operation"] not in OPERATIONS or not isinstance(value["details"], dict) or not value["details"]:
        raise ValueError("Invalid operation")
    context = value["context"]
    if not isinstance(context, dict) or set(context) != {"repository", "root", "branch", "head", "profile", "rules"} or not all(isinstance(x, str) for x in context.values()):
        raise ValueError("Invalid context")
    if not context["root"] or not context["repository"] or len(context["rules"]) != 64:
        raise ValueError("Invalid repository")


def send(conn: socket.socket, payload: dict, deadline: float) -> None:
    data = canonical(payload)
    if not 0 < len(data) <= MAXIMUM:
        raise Mistake("Approval message too large. Review a smaller change")
    conn.settimeout(remaining(deadline))
    conn.sendall(len(data).to_bytes(4, "big") + data)


def receive(conn: socket.socket, deadline: float) -> dict:
    def read(n: int) -> bytes:
        result = bytearray()
        while len(result) < n:
            conn.settimeout(remaining(deadline))
            piece = conn.recv(n - len(result))
            if not piece:
                raise ValueError("Missing response")
            result.extend(piece)
        return bytes(result)

    n = int.from_bytes(read(4), "big")
    if not 0 < n <= MAXIMUM:
        raise ValueError("Message size")
    return unique(read(n))


def exchange(request: dict, deadline: float) -> dict:
    endpoint = channel()
    if not endpoint.is_socket():
        raise Mistake("No approval listener. Start repofiles arbiter listen in the trusted terminal. No action was approved")
    secure(endpoint)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(remaining(deadline))
        conn.connect(str(endpoint))
        send(conn, request, deadline)
        return receive(conn, deadline)


def context(p: Profile, repo: Repo) -> dict:
    return dict(repository=repo.key, root=str(repo.root.resolve()), branch=repo.branch, head=repo.head, profile=p.title, rules=p.fingerprint)


def approve(p: Profile, repo: Repo, operation: str, describe: Callable[[], dict]) -> None:
    """Run before the effect. A broker's boolean, a CLI flag or an expired signature never grants permission."""
    if p.get("arbiter") != passkey.METHOD or not profile.trusted(p):
        raise Mistake(DECLINED)
    try:
        anchor = owner()
        pin = fingerprint(canonical(anchor))
        deadline = time.monotonic() + TIMEOUT
        request = dict(version=1, nonce=secrets.token_hex(32), owner=pin, expires=int(time.time()) + TIMEOUT, operation=operation, context=context(p, repo), details=describe())
        frozen = canonical(request)
        validate_request(request, pin)
        verifier = Verifier(anchor)
        verifier.begin(request)
        verifier.finish(exchange(request, deadline))
        current = profile.load(repo.names())
        if not profile.trusted(current) or current.settings != p.settings or current.get("arbiter") != passkey.METHOD:
            raise Mistake("The selected profile changed during approval. Start again")
        live = dict(request, context=context(current, repo), details=describe())
        if canonical(live) != frozen or canonical(owner()) != canonical(anchor):
            raise Mistake("The action or enrollment changed during approval. Start again")
        validate_request(live, pin)
        remaining(deadline)
    except Mistake:
        raise
    except Exception:  # Deny on a transport, parsing or authenticator error. Never print client data.
        raise Mistake(DECLINED) from None


def status() -> str:
    pinned = owner()
    return f"WebAuthn enrolled. Public record SHA-256 {fingerprint(canonical(pinned))}. {len(pinned['credentials'])} credential(s). No live approval has been tested by this check"


def command(action: str) -> int:
    if action == "status":
        print(status())
        return 0
    from repofiles.approver import enroll, listen

    try:
        if action == "listen":
            listen()
        else:
            enroll(add=action == "add-key")
    except Mistake:
        raise
    except Exception:  # A broken message or dependency is never a reason to skip the check.
        raise Mistake(DECLINED) from None
    return 0
