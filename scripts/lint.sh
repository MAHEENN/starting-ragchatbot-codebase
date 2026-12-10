#!/bin/bash
# Check code quality without changing files. Exits non-zero on any problem.
set -e
cd "$(dirname "$0")/.."

echo "==> isort (check)"
uv run isort --check-only --diff .
echo "==> black (check)"
uv run black --check --diff .
echo "==> flake8"
uv run flake8 .
echo "All lint checks passed."
