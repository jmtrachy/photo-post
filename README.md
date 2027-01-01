# photo-post

A local macOS tool that culls, scores and names post-game soccer photos. Everything runs on your Mac, and photos never leave it.

Early in development: see [`docs/requirements.md`](docs/requirements.md) for what it will do and [`docs/ROADMAP.md`](docs/ROADMAP.md) for the order of work.

## Setup

Requires macOS on Apple Silicon and [`uv`](https://docs.astral.sh/uv/getting-started/installation/). `uv` installs the right Python version (3.13, set in `.python-version`) if you don't have it.

```bash
uv sync
```

This creates `.venv` with the project and its development tools installed.

## Tests and linting

There is no CI, so run every check locally before opening a PR:

```bash
tools/check.sh
```

Or run them one at a time:

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
```

To fix formatting, run `uv run ruff format`.
