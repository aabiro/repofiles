"""One-request local WebAuthn reviewer. Run only in a trusted account with a trusted browser."""

from __future__ import annotations

import contextlib
import html
import json
import os
import secrets
import socket
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from repofiles import arbiter, passkey, safeio
from repofiles.arbiter import DECLINED, TIMEOUT, remaining
from repofiles.passkey import Verifier, canonical, fingerprint, unique
from repofiles.schema import Mistake

PAGE = Path(__file__).with_name("approval.html")


class Local(HTTPServer):
    allow_reuse_address = True

    def server_bind(self) -> None:
        # Avoid host-name lookups. The page never needs network access.
        # Consecutive ceremonies use the enrolled origin. Do not share a live port with another process.
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.socket.bind(self.server_address)
        except OSError:
            raise Mistake("The enrolled local address is unavailable. Check for an active listener. No approval was issued") from None
        self.server_address = self.socket.getsockname()
        self.server_name, self.server_port = "localhost", self.server_address[1]

    def handle_error(self, request: object, client_address: object) -> None:
        # No exception trace or request body on the terminal.
        self.rejected = True


def summary(request: dict) -> list[str]:
    data = request["details"]

    def quoted(value: object) -> str:
        return json.dumps(value, ensure_ascii=True)

    if request["operation"] == "Apply repository settings":
        return [
            ("Replace " if c["previous_sha256"] else "Create ") + quoted(c["file"]) + " with mode " + c["result_mode"] if "file" in c else "Set " + quoted(c["git_config"]) + " to " + quoted(c["set"])
            for c in data["changes"]
        ]
    if request["operation"] == "Agent file operation":
        return [quoted(data["program"]) + " requested " + quoted(data["tool"]), *[quoted(f["path"]) for f in data["files"]]]
    if request["operation"] == "Change GitHub settings":
        return [c["method"] + " " + quoted(c["path"]) for c in data["requests"]]
    return []


def ceremony(server: Local, owner: dict, request: dict, deadline: float, *, registering: bool = False) -> tuple[dict, bytes]:
    verifier = Verifier(owner)
    options = verifier.begin(request, registering=registering)
    address = f"localhost:{server.server_port}"
    if f"http://{address}" != verifier.origin:
        raise Mistake("Wrong origin. No action was approved")
    route = "/" + secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(24)
    result = []
    server.rejected = False
    server.declined = False
    details = dict(request=request, digest=fingerprint(canonical(request)), create=registering, options=options)
    context = request.get("context", {})
    fields = {key.title(): json.dumps(context[key], ensure_ascii=True)[1:-1] or "(none)" for key in ("repository", "root", "branch", "head", "profile") if key in context}
    details.update(
        fields=fields,
        summary=summary(request),
        preview=json.dumps(request["details"], indent=2, sort_keys=True, ensure_ascii=True),
        scope=json.dumps({k: v for k, v in request.items() if k != "details"}, indent=2, sort_keys=True),
    )
    payload = html.escape(canonical(details).decode(), quote=True)
    page = PAGE.read_text("utf-8").replace("{{nonce}}", nonce).replace("{{payload}}", payload).encode()

    class Site(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:
            pass  # Never log the one-time URL, payload or credential.

        def setup(self) -> None:
            self.request.settimeout(min(3, remaining(deadline)))
            super().setup()

        def reply(self, code: int, body: bytes = b"") -> None:
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Permissions-Policy", "publickey-credentials-get=(self), publickey-credentials-create=(self)")
            self.send_header(
                "Content-Security-Policy", f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
            )
            self.end_headers()
            self.wfile.write(body)

        def correct(self) -> bool:
            return self.path == route and self.headers.get_all("Host") == [address] and self.client_address[0] == "127.0.0.1"

        def do_GET(self) -> None:
            if self.correct():
                self.reply(200, page)
            else:
                self.reply(404)

        def do_POST(self) -> None:
            if not self.correct() or self.headers.get_all("Origin") != [verifier.origin] or self.headers.get_all("Content-Type") != ["application/json"] or self.headers.get("Transfer-Encoding"):
                return self.reply(403)
            server.rejected = True  # Closing, cancelling or sending malformed data denies this request.
            lengths = self.headers.get_all("Content-Length") or []
            if len(lengths) != 1 or not lengths[0].isdigit() or not 1 <= int(lengths[0]) <= 65536:
                return self.reply(400)
            try:
                raw = self.rfile.read(int(lengths[0]))
                if len(raw) != int(lengths[0]):
                    raise ValueError
                response = unique(raw)
                remaining(deadline)
                if response == {"decision": "deny"}:
                    server.declined = True
                    return self.reply(204)
                if response == {"decision": "cancel"}:
                    return self.reply(204)
                credential = verifier.finish(response)
                remaining(deadline)
                if request["expires"] <= time.time():
                    raise ValueError
            except Exception:  # Invalid WebAuthn responses must be rejected without returning credential details.
                return self.reply(403)
            self.reply(204)
            result.append((response, credential))
            server.rejected = False

    server.RequestHandlerClass = Site
    print(f"Review only in your trusted browser\n{verifier.origin}{route}", flush=True)
    while not result and not server.rejected:
        server.timeout = remaining(deadline)
        server.handle_request()
    remaining(deadline)
    if server.declined:
        raise Mistake("Declined in the review page. No action was authorized")
    if server.rejected or not result:
        raise Mistake(DECLINED)
    return result[0]


def enroll(*, add: bool = False) -> None:
    """First trust is the owner's explicit local setup. Adding a credential also requires an existing key."""
    passkey.library()
    file = arbiter.directory(create=True) / "owner.json"
    if not add and safeio.ordinary(file):
        raise Mistake("An owner is already enrolled. Use add-key to add a second credential with the first one")
    old = arbiter.owner() if add else None
    if old and len(old["credentials"]) >= 8:
        raise Mistake("The enrollment already has eight credentials")
    before = safeio.snapshot(file)
    with Local(("127.0.0.1", old["port"] if old else 0), BaseHTTPRequestHandler) as server:
        current = old or passkey.first_owner(server.server_port)

        def step(title: str, record: dict, description: str, *, create: bool = False) -> bytes:
            request = dict(operation=title, nonce=secrets.token_hex(32), expires=int(time.time()) + TIMEOUT, details={"purpose": description, "record": fingerprint(canonical(record))})
            _, key = ceremony(server, record, request, time.monotonic() + TIMEOUT, registering=create)
            return key

        new = step("Register a passkey", current, "Register a credential for approval. No repository operation will run.", create=True)
        encoded = passkey.encode(new)
        if encoded in current["credentials"]:
            raise Mistake("This key is already registered")
        only_new = dict(current, credentials=[encoded])
        step("Confirm your new passkey", only_new, "Use the newly registered credential to confirm it works.")
        if old:
            step("Authorize a second key", old, "Use an existing credential to add this new public credential with SHA-256 " + fingerprint(new))
        updated = dict(current, credentials=[*current["credentials"], encoded])
        Verifier(updated)
        if safeio.snapshot(file) != before:
            raise Mistake("Enrollment changed. Start again")
        safeio.write(file, canonical(updated) + b"\n", exclusive=not add)
    print(arbiter.status())


def listen() -> None:
    """Accept at most one request. The client verifies the original WebAuthn response again before taking any action."""
    current = arbiter.owner()
    pin = fingerprint(canonical(current))
    path = arbiter.channel()
    if path.exists() or path.is_symlink():
        raise Mistake("The approval socket is occupied. Check for another listener. No existing file was removed")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as service, Local(("127.0.0.1", current["port"]), BaseHTTPRequestHandler) as server:
        service.bind(str(path))
        created = path.lstat()
        try:
            os.chmod(path, 0o600)
            service.listen(1)
            service.settimeout(TIMEOUT)
            print("Ready for one request. Decline anything you did not initiate.", flush=True)
            conn, _ = service.accept()
            with conn:
                deadline = time.monotonic() + TIMEOUT
                request = arbiter.receive(conn, min(deadline, time.monotonic() + 5))
                arbiter.validate_request(request, pin)
                deadline = min(deadline, time.monotonic() + request["expires"] - time.time())
                response, _ = ceremony(server, current, request, deadline)
                if canonical(arbiter.owner()) != canonical(current):
                    raise Mistake(DECLINED)
                arbiter.send(conn, response, deadline)
        finally:
            with contextlib.suppress(FileNotFoundError):
                if path.is_socket() and os.path.samestat(path.lstat(), created):
                    path.unlink()
    print("Sent one signed decision. Check the requesting process for the result.")
