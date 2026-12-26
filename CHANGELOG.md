# Changelog

## 0.1.3

- The README draws `~/.repofiles` as a tree.
- A new part of the README explains the three Git hooks: when each one runs, what it checks, and when it steps aside.
- The README says exactly which changes the hooks never see.
- The picture at the top shows the pip command too.
- No change to the code.

## 0.1.2

- Windows joins Linux and macOS: the tests run on all three.
- On Windows, your own check commands run in the `sh` that comes with Git for Windows, as Git's hooks do.
- A half-done merge is seen in a file with Windows line endings.
- A version tag publishes the release by itself, to PyPI and to GitHub.

## 0.1.1

- It is on PyPI now: `uv tool install repofiles`.
- The picture in the README shows on PyPI too.
- `repofiles` is one of the package's keywords.
- A branch rule that blocks updates is covered by a test. The code already handled it.

## 0.1.0

First release.
