#!/usr/bin/env bash
# Installs the packed SDK in a fresh project the way a user would, imports it as ESM and CommonJS with $RUNTIME
# (node or bun), checks both entries export at runtime exactly the values their type declarations export, then, on
# node, typechecks every TypeScript code block of the READMEs under TypeScript strict mode.
# Run it after the build: pnpm run consumer-check.
set -euo pipefail
pkg="$(dirname "$0")/.."
pkg=$(cd "$pkg" && pwd)
runtime="${RUNTIME:-node}"
app=$(mktemp -d)
trap 'rm -rf "$app"' EXIT

cp "$pkg"/consumer/* "$app"
if [ "$#" -eq 0 ]; then
  pnpm pack --dir "$pkg" --pack-destination "$app" >/dev/null
else
  cp "$1" "$app"
fi
cd "$app"
echo '{"name":"consumer","private":true,"type":"module"}' >package.json
npm install --silent --no-audit --no-fund ./sandboxplease-*.tgz typescript@~5.9.3 @types/node@^24

"$runtime" esm.mjs
"$runtime" cjs.cjs
"$runtime" exports.mjs
if [ "$runtime" = node ]; then
  node snippets.mjs "$pkg/README.md" "$pkg/../README.md"
  ./node_modules/.bin/tsc -p tsconfig.json
  echo "README snippets typecheck under strict mode"
fi
