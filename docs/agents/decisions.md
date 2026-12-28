# Decisions

Newest first.

## 2026-12-28. Keep integrations optional

- The base CLI needs no agent. The shared starter offers `AGENTS.md`. A client pointer or gateway needs its own explicit setting. Preserve existing files during upgrades.
- Gateways start off. Enabling even one client requires [Arbiter](../arbiter.md) and a fresh verified response for every eligible operation. A request cannot identify its author. A model, MCP dialogue or timeout cannot supply consent. Keep local Git hooks and the base CLI available without any agent.
- Check the effective assignment after inheritance and old key conversion. Read older profiles and packs for diagnosis. Never install an approval-free gateway. Test the same outcomes for each client, then verify discovery and enforcement separately.

## 2026-12-26: Settings live outside the repo

- Why: like dotfiles, they belong to a person and follow them everywhere.
- What else was considered: a settings file in each repo. `pack` covers the case that needs one, a build server.

## 2026-12-26: No packages

- Why: a tool that runs on every commit should start fast and have nothing to break.
- What would change our mind: checking workflow files properly needs a YAML reader. For now, patterns are enough.

## 2026-12-26: The GitHub CLI holds the token

- Why: this tool never has to store or see one.
