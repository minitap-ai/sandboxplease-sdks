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

`scripts/integration.sh` runs both SDKs' e2e and contract suites and the examples against any API you point it at
(its header lists the variables). The API repository runs it before every API change merges, against the last released
SDK (`scripts/compat.sh`) and nightly against `main`, so an API change cannot break the published SDKs unnoticed. CI
runs the contract suites against the staging API on `main`, nightly, and on the API sync pull request.

## Pull requests generated from the API

The API publishes an OpenAPI 3.1 spec at `/v1/openapi.json`, and both SDKs take their wire types from it. `openapi.json`
at the root is the copy they are generated from:

- the response types: `typescript/src/wire.ts` (`pnpm run types`, with `openapi-typescript`) and
  `python/src/sandboxplease/_wire.py` (`uv run python scripts/gen_types.py`, with `datamodel-code-generator`, as
  `TypedDict`s). Each generator lists the spec schemas it exports and the SDK name they get.
- the capability types: `typescript/src/capabilities.ts` and `python/src/sandboxplease/_capabilities.py`
  (`python3 scripts/gen_capabilities.py`), from `/v1/catalog/capabilities`, which types every capability's value.

Do not edit generated files by hand; CI fails when one no longer matches `openapi.json`. Request parameters
(`CreateSandboxParams`, `ExecOptions`, keyword arguments in Python), `ExecResult`, streaming, retries and errors are
the hand-written layer on top.

The [API sync workflow](.github/workflows/api-sync.yml) downloads the spec and regenerates everything every day and after
each API deploy, from the staging API (production when staging does not answer). When anything changed, it opens or
updates a single pull request from the `bot/api-sync` branch, labelled `api-sync`, with:

- `openapi.json`, the regenerated types and the refreshed public API reports,
- a line under `## Unreleased` in `CHANGELOG.md`,
- the version the release gate asks for (`python3 scripts/release_gate.py bump`).

It then approves the CI run of that pull request (GitHub holds runs of bot-opened PRs for approval), which includes
the staging contract. A maintainer merges it once the API change it follows is in
production. A newer API change updates the same pull request rather than opening another.

To regenerate locally: `curl -o openapi.json https://api.staging.sandboxplease.com/v1/openapi.json`, then
`pnpm run types` in `typescript/`, `uv run python scripts/gen_types.py` in `python/`,
`python3 scripts/gen_capabilities.py --changelog`, and refresh both API reports.

When the API adds a schema, classify it in `typescript/scripts/gen-types.mjs`: `EXPORTED` when a user can meet it in a
response (add it to `PUBLIC` in `python/scripts/gen_types.py` too, so `sandboxplease` re-exports it), `INLINED`
otherwise. A schema the spec does not have yet is skipped, so you can classify it before the API sync brings it. CI's
`generators take the live API spec` job runs both generators against the staging spec on every PR and every night,
and fails with the schema to classify. The sync itself inlines an unclassified schema rather than stop, and opens an
`api-sync-failed` issue whenever it fails.

## Proposing changes

- Bugs and feature requests: open an issue with the templates. For a capability or field the API has but the SDKs lack,
  say which; the API sync covers response fields and capabilities, new endpoints and parameters land by hand in both
  SDKs.
- Code: fork, branch, and open a pull request against `main`. CI runs on forks without any secret; maintainers run the
  integration suites before merging.
- Behavior of the API itself (pricing, providers, limits) is not in this repository: tell us through
  [support](https://sandboxplease.com/support).

## Public API and versions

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
