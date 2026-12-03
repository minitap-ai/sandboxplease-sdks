#!/usr/bin/env bash
# Runs both SDKs' e2e and contract suites, the capability drift check and the examples against a running API.
# Usage: scripts/integration.sh [sdk-checkout, default this one]
# Needs SANDBOXPLEASE_BASE_URL and SANDBOXPLEASE_TEST_API_KEY. The e2e suites also need an API with simulated providers,
# SANDBOXPLEASE_E2E_FAKE=1 and an unfunded SANDBOXPLEASE_TEST_BROKE_API_KEY. SANDBOXPLEASE_SURFACE_MANIFEST (the API's
# surface-matrix.json) adds the surface check. SKIP_CAPABILITY_DRIFT=1 skips both checks, for an older SDK.
# CAPABILITY_DRIFT_ADVISORY=1 turns drift in what the API sync pull request generates (capability types, response
# fields) into a warning; hand-written surfaces (routes, request fields, prices) still fail.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
sdk_dir=$(cd "${1:-$here/..}" && pwd)
: "${SANDBOXPLEASE_BASE_URL:?set SANDBOXPLEASE_BASE_URL to the API under test}"
: "${SANDBOXPLEASE_TEST_API_KEY:?set SANDBOXPLEASE_TEST_API_KEY to a funded key of that API}"

require_executed_tests() {
  python3 - "$1" <<'PY'
import sys
import xml.etree.ElementTree as xml

cases = xml.parse(sys.argv[1]).findall(".//testcase")
if not cases or any(case.find("skipped") is not None for case in cases):
    sys.exit("Expected integration tests to execute without skips.")
print(f"Verified {len(cases)} integration tests executed.")
PY
}

(cd "$sdk_dir/typescript" && pnpm install --frozen-lockfile)
(cd "$sdk_dir/python" && uv sync --locked)
if [ "${REQUIRE_INTEGRATION_TESTS:-}" = 1 ]; then
  (
    reports=$(mktemp -d)
    trap 'rm -rf "$reports"' EXIT
    for suite in e2e contract; do
      ts_report="$reports/ts-$suite.xml"
      py_report="$reports/py-$suite.xml"
      (cd "$sdk_dir/typescript" && pnpm exec vitest run "test/$suite.test.ts" --reporter=default --reporter=junit --outputFile.junit="$ts_report")
      require_executed_tests "$ts_report"
      (cd "$sdk_dir/python" && uv run --locked pytest "tests/test_$suite.py" --junitxml="$py_report")
      require_executed_tests "$py_report"
    done
  )
else
  (cd "$sdk_dir/typescript" && pnpm run test)
  (cd "$sdk_dir/python" && uv run pytest)
fi
# A released SDK only misses capabilities and fields added since, which the API still accepts.
if [ "${REQUIRE_INTEGRATION_TESTS:-}" = 1 ] || [ -z "${SKIP_CAPABILITY_DRIFT:-}" ]; then
  python3 "$sdk_dir/scripts/gen_capabilities.py" --api "$SANDBOXPLEASE_BASE_URL" --check ${CAPABILITY_DRIFT_ADVISORY:+--advisory}
  if [ -n "${SANDBOXPLEASE_SURFACE_MANIFEST:-}" ]; then
    python3 "$here/surface_check.py" "$SANDBOXPLEASE_SURFACE_MANIFEST" "$sdk_dir" ${CAPABILITY_DRIFT_ADVISORY:+--advisory}
  fi
fi
(cd "$sdk_dir/typescript" && pnpm run build)
(cd "$sdk_dir/examples/typescript" && pnpm install --frozen-lockfile && pnpm run typecheck && pnpm run test)
(cd "$sdk_dir/examples/python" && uv sync --locked && uv run ruff format --check . && uv run ruff check . && uv run pyright && uv run pytest)
