"""Use Yubico's optional WebAuthn server. The public credential must be enrolled by the owner on a trusted device."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from typing import Any

from repofiles.schema import Mistake

RP = "localhost"
METHOD = {"method": "webauthn"}


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii")


def unique(raw: bytes) -> dict:
    def fields(pairs: list) -> dict:
        out = dict(pairs)
        if len(out) != len(pairs):
            raise ValueError("Duplicate field")
        return out

    result = json.loads(raw.decode("utf-8"), object_pairs_hook=fields)
    if not isinstance(result, dict):
        raise ValueError("Expected an object")
    canonical(result)  # also reject infinity and NaN
    return result


def fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def proof_challenge(request: dict) -> bytes:
    """A different signed challenge for every invocation, even for identical work."""
    return hashlib.sha256(b"repofiles/approve/v1\n" + canonical(request)).digest()


def library() -> tuple[Any, Any]:
    try:
        from importlib.metadata import version

        from fido2 import webauthn
        from fido2.server import Fido2Server

        numbers = version("fido2").split(".")
        if int(numbers[0]) != 2 or int(numbers[1]) < 3:
            raise ValueError
    except (ImportError, OSError, ValueError, IndexError):
        raise Mistake("Verified approval needs the optional repofiles[arbiter] dependency. No action was authorized") from None
    return webauthn, Fido2Server


def encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def decode(text: str) -> bytes:
    return base64.b64decode(text, validate=True)


class Verifier:
    """A single in-memory ceremony. Never accept client-supplied expected origins or challenges."""

    def __init__(self, owner: dict):
        self.api, server = library()
        if set(owner) != {"version", "port", "user", "credentials"} or type(owner["version"]) is not int or owner["version"] != 1:
            raise ValueError("Invalid enrollment")
        port = owner["port"]
        if type(port) is not int or not 1024 <= port <= 65535 or not isinstance(owner["credentials"], list):
            raise ValueError("Invalid enrollment")
        self.origin = f"http://{RP}:{port}"
        self.user = decode(owner["user"])
        if len(self.user) != 32:
            raise ValueError("Invalid user identifier")
        self.credentials = [self.api.AttestedCredentialData(decode(entry)) for entry in owner["credentials"]]
        if len({c.credential_id for c in self.credentials}) != len(self.credentials):
            raise ValueError("Duplicate credential")
        self.server = server(self.api.PublicKeyCredentialRpEntity(id=RP, name="repofiles Arbiter"), verify_origin=lambda origin: origin == self.origin)
        self.uv = self.api.UserVerificationRequirement.REQUIRED
        self.state = None

    def begin(self, request: dict, *, registering: bool = False) -> dict:
        if self.state is not None:
            raise ValueError("Already started")
        challenge = proof_challenge(request)
        if registering:
            api = self.api
            user = api.PublicKeyCredentialUserEntity(id=self.user, name="repofiles owner", display_name="repofiles owner")
            options, state = self.server.register_begin(
                user, credentials=self.credentials, resident_key_requirement=api.ResidentKeyRequirement.PREFERRED, user_verification=self.uv, challenge=challenge
            )
        else:
            if not self.credentials:
                raise ValueError("Enrollment required")
            options, state = self.server.authenticate_begin(self.credentials, user_verification=self.uv, challenge=challenge)
        self.state = (registering, state)
        return dict(options)["publicKey"]

    def finish(self, response: dict) -> bytes:
        saved, self.state = self.state, None
        if saved is None or response.get("type") != "public-key" or not response.get("id") or response.get("id") != response.get("rawId"):
            raise ValueError("Invalid or consumed assertion")
        registering, state = saved
        if registering:
            registration = self.api.RegistrationResponse.from_dict(response)
            data = self.server.register_complete(state, registration)
            if not data.credential_data or data.credential_data.credential_id != registration.raw_id:
                raise ValueError("Wrong credential")
            return bytes(data.credential_data)
        assertion = self.api.AuthenticationResponse.from_dict(response)
        if assertion.response.user_handle is not None and assertion.response.user_handle != self.user:
            raise ValueError("Wrong account")
        return bytes(self.server.authenticate_complete(state, self.credentials, assertion))


def first_owner(port: int) -> dict:
    return dict(version=1, port=port, user=encode(secrets.token_bytes(32)), credentials=[])
