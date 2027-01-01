#!/bin/sh
# Run every check that must pass before a PR is opened. Stops at the first failure.
set -eu
cd "$(dirname "$0")/.."

uv sync --locked
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked pytest -ra

echo "All checks passed."
