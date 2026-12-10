#!/bin/bash
# Format the codebase in place: sort imports (isort), then format (black).
set -e
cd "$(dirname "$0")/.."

echo "==> isort"
uv run isort .
echo "==> black"
uv run black .
