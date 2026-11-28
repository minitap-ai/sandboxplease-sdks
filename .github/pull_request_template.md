## What and why

## Checklist

- [ ] Both SDKs, when the change is a feature (TypeScript and Python stay at parity)
- [ ] Tests that exercise the behavior
- [ ] A line under `## Unreleased` in `CHANGELOG.md`, or the `no-changelog` label when users cannot notice it
- [ ] `pnpm run api` / `uv run python scripts/api_surface.py` rerun if the public API changed
