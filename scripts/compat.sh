#!/usr/bin/env bash
# Runs scripts/integration.sh on the last released SDK (latest v* tag, main before the first release), so users still on
# that version keep working with the API under test. Same environment as scripts/integration.sh.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/.." && pwd)
ref=$(git -C "$repo" tag -l 'v[0-9]*.[0-9]*.[0-9]*' --sort=-v:refname | head -1)
ref="${ref:-origin/main}"
old=$(mktemp -d)
trap 'git -C "$repo" worktree remove --force "$old" >/dev/null 2>&1 || true' EXIT

echo "Released SDK under test: $ref ($(git -C "$repo" rev-parse --short "$ref"))"
git -C "$repo" worktree add --detach "$old" "$ref" >/dev/null
# v0.2.0 shipped an examples lock still recording 0.1.0; the release gate now refuses that, older tags keep it.
for project in python examples/python; do (cd "$old/$project" && uv lock --quiet); done
SKIP_CAPABILITY_DRIFT=1 "$here/integration.sh" "$old"
