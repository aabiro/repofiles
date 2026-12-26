# Decisions

Newest first.

## 2026-12-26: Settings live outside the repo

- Why: like dotfiles, they belong to a person and follow them everywhere.
- What else was considered: a settings file in each repo. `pack` covers the case that needs one, a build server.

## 2026-12-26: No packages

- Why: a tool that runs on every commit should start fast and have nothing to break.
- What would change our mind: checking workflow files properly needs a YAML reader. For now, patterns are enough.

## 2026-12-26: The GitHub CLI holds the token

- Why: this tool never has to store or see one.
