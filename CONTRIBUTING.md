# Contributing

Thanks for helping. Bug reports, fixes, docs and examples are all welcome.

## Before you start

- Open an issue first for anything bigger than a small fix, so we can agree on the shape before you write it.
- Security issues never go in a public issue: see [SECURITY.md](SECURITY.md).
- By contributing you agree to the [Code of Conduct](CODE_OF_CONDUCT.md) and to license your work under the
  [MIT License](LICENSE).

## Set up

Install [Node.js](https://nodejs.org/) 24, pnpm (use the version in [package.json](typescript/package.json)), and
[uv](https://docs.astral.sh/uv/getting-started/installation/). Run these commands from the SDK repository root.
The suites run against HTTP test doubles and require no API key or router checkout.

```bash
(
  set -e
  cd typescript
  pnpm install --frozen-lockfile
  pnpm run lint && pnpm run typecheck && pnpm run test && pnpm run build
  pnpm run api:check && pnpm run consumer-check
)

(
  set -e
  cd python
  uv sync --locked
  uv run ruff format --check . && uv run ruff check . && uv run pyright && uv run pytest
  uv run python scripts/api_surface.py --check
  uv build && uvx twine==6.2.0 check --strict dist/*
)
```

Both SDKs expose the same features with each language's conventions (`camelCase` options and `await using` in
TypeScript, `snake_case` and `with` in Python). A feature lands in both, in the same pull request.

## Pull requests

- One change per pull request, with a [conventional commit](https://www.conventionalcommits.org) title
  (`feat:`, `fix:`, `docs:`, `chore:`, ...).
- Tests exercise behavior: the unit suites use a fake HTTP server, the integration suites a running API.
- Every change users can notice adds a line under `## Unreleased` in [CHANGELOG.md](CHANGELOG.md).

## Continuous integration

[CI](.github/workflows/ci.yml) runs contributor checks on GitHub-hosted runners for all pull requests, including
forks. It tests the packed npm package on Node 20, 22, 24 and Bun, covering ESM and CommonJS imports and strict
TypeScript typechecking of the README snippets. It tests Python 3.10 to 3.14 and installs both Python distributions
in clean environments.

## Optional API integration tests

The contract suites use a running SandboxPlease API to exercise create, exec, files, cleanup, and error handling.
They use funded credits. Use a dedicated test workspace and a scoped key. Set `SANDBOXPLEASE_TEST_API_KEY` in your
shell and, for a compatible API at a different base URL, set `SANDBOXPLEASE_BASE_URL`.

```bash
(cd typescript && pnpm exec vitest run test/contract.test.ts)
(cd python && uv run --locked pytest tests/test_contract.py)
```

Maintainers also run broader end-to-end tests against simulated providers before release.

## Public API and versions

To regenerate capability types from the public catalog, run `python3 scripts/gen_capabilities.py --changelog`
and refresh both API reports.

Other code depends on these SDKs, so CI guards what users see:

- The public API of each SDK is checked in: `typescript/etc/sandboxplease.api.md` (API Extractor) and
  `python/etc/sandboxplease.api.txt`. CI fails when the code no longer matches; regenerate with `pnpm run api` in
  `typescript/` and `uv run python scripts/api_surface.py` in `python/`, and review the diff as the change users get.
- Both SDKs share one version (`typescript/package.json`, `typescript/src/version.ts`, `python/pyproject.toml`).
  Since the last `v<x.y.z>` tag, a removed or changed API line (or a `griffe check` break) needs a major bump, an
  addition a minor one, any other source change a patch. Below 1.0.0 each level shifts down one (breaking → minor).
- Every user-facing change adds a line under `## Unreleased` in `CHANGELOG.md`. Label the PR `no-changelog` when
  users cannot notice it.

`python3 scripts/release_gate.py plan` prints the next version and why; CI runs `check` on every PR.
