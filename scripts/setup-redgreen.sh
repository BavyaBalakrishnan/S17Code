#!/usr/bin/env bash
# Prepare the RedGreen sandbox.
#
# fixer-sandbox/ ships as plain files because a nested .git inside this repo
# would become a submodule. But the coding surface needs it to BE a git repo:
# git_diff shows the agent's patch, git_reset is what rejecting an attempt
# looks like, and the Discard button in the UI is `git checkout -- .`.
#
# Safe to re-run. It refuses to touch a sandbox that already has history.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
sandbox="$root/fixer-sandbox"

if [[ ! -d "$sandbox" ]]; then
  echo "fixer-sandbox/ is missing from $root" >&2
  exit 1
fi

if [[ -d "$sandbox/.git" ]]; then
  echo "✓ sandbox already initialised — leaving it alone"
else
  git -C "$sandbox" init -q
  git -C "$sandbox" add -A
  git -C "$sandbox" -c user.email=redgreen@local -c user.name=RedGreen \
      commit -qm "seed sandbox with four broken modules and their tests"
  echo "✓ sandbox initialised at $sandbox"
fi

echo
echo "Seeded failures (this is the starting state a demo expects):"
( cd "$sandbox" && python -m pytest -q --no-header --tb=no 2>&1 | tail -3 ) || true

cat <<EOF

Next:
  1. Put this path in S17Code/.env
         S17_WORKSPACE=$sandbox
  2. Start the gateway (port 8111) and this service (port 8113).
  3. Open  http://127.0.0.1:8113/fixer/?token=\$S17_CONTROL_TOKEN

Reset between demo runs with the UI button, or:
  git -C "$sandbox" checkout -- .
EOF
