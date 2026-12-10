#!/bin/bash
# Run every quality check: lint, then the test suite.
# Extra arguments go to pytest, e.g. ./scripts/check.sh -k "not live"
set -e
cd "$(dirname "$0")/.."

./scripts/lint.sh
echo "==> pytest"
uv run pytest "$@"
