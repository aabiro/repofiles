"""Shared file tool names and path matching for the approval gateway."""

import fnmatch
import re

if __name__ == "__main__":
    raise SystemExit(2)

# The tools of each program that change one file, and the fields of the tool's input that name the file.
FILE_TOOLS = {
    "claude": {"Write": ("file_path",), "Edit": ("file_path",), "MultiEdit": ("file_path",), "NotebookEdit": ("notebook_path", "file_path")},
    "gemini": {"write_file": ("file_path",), "replace": ("file_path",)},
}


def same(name: str, glob: str) -> bool:
    """Compare without regard to case. Folding can turn one letter into two (the German sharp s into ss), and then `?` no longer fits,
    so the name is also compared letter for letter. Either way may say yes: one file too many protected is the safe mistake."""
    return fnmatch.fnmatchcase(name.casefold(), glob.casefold()) or re.match(fnmatch.translate(glob), name, re.IGNORECASE) is not None


def matches(path: str, pattern: str) -> bool:
    """Match a name anywhere, a path from the top, or a directory and its contents."""
    if pattern.endswith("/"):
        # Compare complete components so build*/ matches build-x/ but not rebuild-x/.
        parts, wanted = path.split("/"), pattern[:-1].split("/")
        return any(all(same(parts[start + i], glob) for i, glob in enumerate(wanted)) for start in range(len(parts) - len(wanted) + 1))
    return same(path, pattern) or ("/" not in pattern and same(path.rsplit("/", 1)[-1], pattern))
