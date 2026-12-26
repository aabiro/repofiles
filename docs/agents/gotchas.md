# Gotchas

- Tests that need a fake key build it from two pieces, or the hook stops the commit.
- After changing `schema.py`, run `python docs/make_settings.py`. A test fails if you forget.
- After changing a starter, run `repofiles apply` and `repofiles pack` here, because this repo uses them.
- GitHub doesn't send everything back as it was sent. A ruleset's `update` rule comes back without its parameters, for branches and tags alike. When the pretend GitHub in the tests and the real one disagree, change the pretend one first.
