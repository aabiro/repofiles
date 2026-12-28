"""Find profiles, put them together, and take their fingerprint."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from repofiles import lock, safeio
from repofiles.schema import Mistake, validate

STARTERS = Path(__file__).parent / "starters"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)?\Z")


def home() -> Path:
    return Path(os.environ.get("REPOFILES_HOME") or Path.home() / ".repofiles")


def checked_home(*, changing_lock: bool = False) -> Path:
    """Do not make a different application's data part of this CLI's settings."""
    root = home().absolute()
    default = Path.home() / ".repofiles"
    folder = root.resolve()
    if folder in (Path.home().resolve(), *Path.home().resolve().parents) or root.is_symlink():
        raise Mistake("Choose a dedicated directory for REPOFILES_HOME")
    if folder != default.resolve() and folder.is_relative_to(default.resolve()):
        raise Mistake("Choose a separate REPOFILES_HOME outside ~/.repofiles")
    if root.exists():
        if not root.is_dir():
            raise Mistake(f"{root} is not a directory")
        if (
            any(root.iterdir())
            and not any((root / n).is_file() for n in ("repos.json", "trusted.json"))
            and not (any(root.glob("profiles/*/profile.toml")) or any(root.glob("from/*/profiles/*/profile.toml")))
        ):
            raise Mistake(f"{root} already contains other files. Choose a separate REPOFILES_HOME, for example ~/.repofiles-cli")
        if not changing_lock and lock.is_locked(root):
            raise Mistake(f"{root} is locked or read-only")
    return root


def private_text(path: Path, text: str) -> None:
    """New settings belong to their creator. Do not write through a link."""
    safeio.write(path, text.encode())


@dataclass
class Profile:
    names: list[str]
    settings: dict[str, Any] = field(default_factory=dict)
    folders: list[Path] = field(default_factory=list)  # nearest first
    fingerprint: str = ""
    borrowed: bool = False  # part of it came from somebody else

    @property
    def title(self) -> str:
        return " + ".join(self.names)

    def get(self, key: str, default: Any = None) -> Any:
        return self.settings.get(key, default)

    def find(self, kind: str, name: str) -> Path:
        """A file from the nearest profile that has it. Never outside that profile's folder."""
        for folder in self.folders:
            root = (folder / kind).resolve()
            path = (root / name).resolve()
            if path.is_relative_to(root) and path.is_file():
                return path
        raise Mistake(f"{self.title}: no {kind}/{name} in any of its profiles")


def places() -> list[tuple[str, Path]]:
    return [("yours", home() / "profiles"), ("borrowed", home() / "from"), ("starter", STARTERS)]


def folder_of(kind: str, root: Path, name: str) -> Path:
    """Borrowed profiles are called owner/name and sit in from/owner/profiles/name."""
    if kind != "borrowed":
        return root / name
    owner, _, rest = name.partition("/")
    return root / owner / "profiles" / rest if rest else root / owner / "no such profile"


def listing() -> list[tuple[str, str, str]]:
    """(name, where it is from, about) for every profile."""
    out, seen = [], set()
    for kind, root in places():
        for file in sorted(root.glob("*/profiles/*/profile.toml" if kind == "borrowed" else "*/profile.toml")) if root.is_dir() else []:
            name = f"{file.parents[2].name}/{file.parent.name}" if kind == "borrowed" else file.parent.name
            if name not in seen and NAME.match(name):
                seen.add(name)
                try:
                    about = tomllib.loads(file.read_text("utf-8")).get("about", "")
                except tomllib.TOMLDecodeError:
                    about = "Invalid TOML. Run repofiles doctor"
                out.append((name, kind, about))
    return out


def locate(name: str, below: Path | None = None) -> Path:
    """The folder of a profile. A profile that extends its own name gets the next one down, so yours can build on a starter."""
    wanted = name.removeprefix("starter:")
    if not NAME.match(wanted) or ".." in wanted:
        raise Mistake(f"{name!r} is not a profile name")
    roots = [("starter", STARTERS)] if name.startswith("starter:") else places()
    for kind, root in roots:
        folder = folder_of(kind, root, wanted)
        if (folder / "profile.toml").is_file() and folder != below:
            return folder
    known = ", ".join(n for n, _, _ in listing())
    raise Mistake(f"No profile called {wanted!r}. There is: {known}")


def _merge(base: dict[str, Any], new: dict[str, Any], replace: list[str]) -> dict[str, Any]:
    out = dict(base)
    for key, value in new.items():
        old = out.get(key)
        if key in replace:
            out[key] = value
        elif isinstance(old, dict) and isinstance(value, dict):
            out[key] = _merge(old, value, [])
        elif isinstance(old, list) and isinstance(value, list):
            out[key] = old + [v for v in value if v not in old]
        else:
            out[key] = value
    return out


def _load(folder: Path, trail: tuple[Path, ...], done: list[Path]) -> dict[str, Any]:
    if folder in trail:
        raise Mistake("These profiles extend each other in a circle: " + " > ".join(p.name for p in (*trail, folder)))
    try:
        raw = tomllib.loads((folder / "profile.toml").read_text("utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise Mistake(f"{folder / 'profile.toml'}: {e}") from None
    mine = validate(raw, folder.name)
    out: dict[str, Any] = {}
    shared = folder.parent.parent.name if folder.is_relative_to(home() / "from") else ""
    for parent in mine.pop("extends", []):
        if shared and (folder.parent / parent / "profile.toml").is_file() and folder.parent / parent != folder:
            parent = f"{shared}/{parent}"  # a borrowed profile means its own neighbour, not yours
        out = _merge(out, _load(locate(parent, folder), (*trail, folder), done), [])
    if folder in done:
        done.remove(folder)
    done.append(folder)
    return _merge(out, mine, mine.pop("replace", []))


def fingerprint(folders: list[Path]) -> str:
    """SHA-256 over every file of every profile used: its place, its size and its bytes. The order profiles are used in counts."""
    whole = hashlib.sha256(b"repofiles-1\n")
    for folder in folders:
        whole.update(f"profile {folder.name}\n".encode())
        for file in sorted(p for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
            data = file.read_bytes()
            whole.update(f"{file.relative_to(folder).as_posix()} {len(data)} {hashlib.sha256(data).hexdigest()}\n".encode())
    return whole.hexdigest()


def load(names: list[str]) -> Profile:
    if not names:
        raise Mistake("Name at least one profile")
    done: list[Path] = []
    settings: dict[str, Any] = {}
    for name in names:
        settings = _merge(settings, _load(locate(name), (), done), [])
    borrowed = any(f.is_relative_to(home() / "from") for f in done)
    return Profile(list(names), settings, done[::-1], fingerprint(done), borrowed)


# A pack is one file with the finished settings in it, for a build server or a teammate that doesn't have your ~/.repofiles.


def pack(p: Profile) -> str:
    keep = {k: v for k, v in p.settings.items() if k != "files.copy"}
    return json.dumps({"repofiles_pack": 1, "profiles": p.names, "fingerprint": p.fingerprint, "settings": keep}, indent=2, sort_keys=True) + "\n"


def unpack(path: Path) -> Profile:
    try:
        d = json.loads(path.read_text("utf-8"))
        if type(d["repofiles_pack"]) is not int or d["repofiles_pack"] != 1 or not isinstance(d["settings"], dict):
            raise ValueError
        settings = validate(d["settings"], path.name)
        return Profile(list(d["profiles"]), settings, [], str(d["fingerprint"]))
    except (OSError, ValueError, KeyError, TypeError):
        raise Mistake(f"{path} is not a repofiles pack") from None


# Which repo uses which profiles, and which borrowed ones you have agreed to.


def _book(name: str) -> dict[str, Any]:
    file = home() / name
    try:
        data = json.loads(file.read_text("utf-8")) if safeio.ordinary(file) else {}
    except (UnicodeError, json.JSONDecodeError):
        raise Mistake(f"Cannot read {file}. Your settings were left alone") from None
    if not isinstance(data, dict):
        raise Mistake(f"Expected a table in {file}")
    return data


def _write_book(name: str, data: dict[str, Any]) -> None:
    file = checked_home() / name
    if not file.parent.is_dir():
        raise Mistake("There is no ~/.repofiles yet. Run: repofiles init")
    try:
        private_text(file, json.dumps(data, indent=2, sort_keys=True) + "\n")
    except PermissionError:
        raise Mistake("Your repofiles are locked. Run: repofiles unlock") from None


def repos() -> dict[str, list[str]]:
    return _book("repos.json")


def assign(repo_key: str, names: list[str]) -> None:
    _write_book("repos.json", repos() | {repo_key: names})


def trusted(p: Profile) -> bool:
    return not p.borrowed or _book("trusted.json").get(p.title) == p.fingerprint


def trust(p: Profile) -> None:
    _write_book("trusted.json", _book("trusted.json") | {p.title: p.fingerprint})
