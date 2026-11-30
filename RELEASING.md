# Releasing the SDKs

Both packages use the same `x.y.z` version and Git tag `v<x.y.z>`. The public source repository is
[minitap-ai/sandboxplease-sdks](https://github.com/minitap-ai/sandboxplease-sdks).

## Configure publishing

- Maintain primary and recovery access with two-factor authentication for each registry.
- Protect `main`, and allow only repository admins to create, move or delete `v*` tags. The npm and PyPI jobs run in
  the `release` GitHub environment, restricted to `v*` tags, with the release approver as required reviewer and no
  admin bypass. Restrict the `testpypi` environment to `main` with a reviewer.
- Register a [pending PyPI trusted publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)
  for `sandboxplease`. Use owner `minitap-ai`, repository `sandboxplease-sdks`, workflow `publish.yml`, and
  environment `release`. For a rehearsal, configure a separate publisher at test.pypi.org with environment `testpypi`.
- Configure [npm trusted publishing](https://docs.npmjs.com/trusted-publishers/) with the same owner, repository and
  workflow, and environment `release`. Confirm whether the registry will allow configuration before the first publish.
  If it requires an existing package, follow the bootstrap procedure below.
- Leave the GitHub repository variables `ENABLE_PYPI_PUBLISH`, `ENABLE_NPM_PUBLISH` and `ENABLE_TESTPYPI_PUBLISH`
  unset until their matching environment protections and registry identities have been verified. Set an enabled
  variable to the exact string `true`. Publishing jobs use OIDC and require no registry token in GitHub.

Every registry credential lives in the `release` environment: a trusted-publisher identity is bound to it, and any
registry token added later is an environment secret of `release`, never a repository secret. A tag push therefore
builds and verifies the packages but uploads nothing until the release approver approves the deployment.

## Prepare and verify the release

1. Run `python3 scripts/release_gate.py plan` to see the next version. Run
   `python3 scripts/release_gate.py prepare <version>` to update the manifests, JS version, and changelog. Refresh
   `python/uv.lock` with `uv lock --project python` if the version changed. In the first approved release commit,
   remove `"private": true` from `typescript/package.json` and `Private :: Do Not Upload` from
   `python/pyproject.toml`. Enable the install badges when both packages are available.
2. Review and merge the release changes. Verify contributor CI and the maintainer integration suites at that commit.
3. Dispatch [Publish](https://github.com/minitap-ai/sandboxplease-sdks/actions/workflows/publish.yml) on `main` with
   `upload_testpypi` off. The workflow builds and verifies the wheel, sdist and npm tarball and records SHA-256 hashes.
   Download and inspect all three distributions. Run the SDK quickstart from the packed files in a dedicated test
   workspace. After the release markers are removed, rehearse npm locally with
   `npm publish ./sandboxplease-<version>.tgz --dry-run --access public`.
4. For a [TestPyPI rehearsal](https://packaging.python.org/en/latest/guides/using-testpypi/), pick a version unused on
   TestPyPI and verify its protected publisher. Dispatch on `main` with `upload_testpypi` on and enter the exact
   candidate version in `test_version` after approval. Download
   the exact project/version with `--no-deps` from the TestPyPI index. In a clean environment install its dependencies
   from production PyPI and install the downloaded distributions by path. Exercise Python sync and async. Disable
   `ENABLE_TESTPYPI_PUBLISH` after the rehearsal.
5. Confirm name availability and ownership on both production registries. Enable the appropriate publishers and tag
   the approved commit once. The tag check requires the versions to match, package publication markers to be removed,
   and the commit to be on `main`. Both releases use the artifact files verified by their build jobs.
6. Check registry versions and hashes, verify provenance for OIDC uploads, and install both exact versions from
   scratch. Run a real provider quickstart with scoped credentials and confirm cleanup. Create release notes and
   announce only after both registries work.

## First npm release if registry bootstrap is required

Leave `ENABLE_NPM_PUBLISH` unset. Download the actual npm tarball from the approved tag's workflow, verify its
SHA-256 digest, inspect its contents, and dry-run the publish. The authorized npm maintainer can publish that same
tarball interactively using their 2FA-enabled account. Configure the npm trusted publisher immediately afterward,
restrict token-based publishing in the registry, and enable the workflow publisher before the next release.

## Recover from a partial release

Check the destination registry and hashes before retrying. Retry only a missing upload from the same release run.
If a version needs a fix, publish a new version. Yank a defective PyPI release or deprecate the npm version as
appropriate, and record the recovery in the release notes.
