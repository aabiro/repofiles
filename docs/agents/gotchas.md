# Gotchas

- Tests that need a fake key build it from two pieces, or the hook stops the commit.
- After changing `schema.py`, run `python docs/make_settings.py`. A test fails if you forget.
- After changing a starter, run `repofiles apply` and `repofiles pack` here, because this repo uses them.
