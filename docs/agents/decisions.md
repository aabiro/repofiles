# Decisions

Newest first.

## 2026-12-28. Keep integrations optional

- The base CLI needs no agent. The shared starter offers `AGENTS.md`. A client pointer or gateway needs its own explicit setting. Preserve existing files during upgrades.
- A gateway cannot establish who submitted a call. [Arbiter](../arbiter.md) requires a verified one-use response for eligible operations. A model or MCP dialogue cannot approve by itself.
- Keep WebAuthn as an optional extra. Use the same refusal and approval cases for each adapter. Verify client discovery and enforcement separately.

## 2026-12-26: Settings live outside the repo

- Why: like dotfiles, they belong to a person and follow them everywhere.
- What else was considered: a settings file in each repo. `pack` covers the case that needs one, a build server.

## 2026-12-26: No packages

- Why: a tool that runs on every commit should start fast and have nothing to break.
- What would change our mind: checking workflow files properly needs a YAML reader. For now, patterns are enough.

## 2026-12-26: The GitHub CLI holds the token

- Why: this tool never has to store or see one.
