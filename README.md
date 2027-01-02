# photo-post

A local macOS tool that culls, scores and names post-game soccer photos. Everything runs on your Mac, and photos never leave it.

Early in development: see [`docs/requirements.md`](docs/requirements.md) for what it will do and [`docs/ROADMAP.md`](docs/ROADMAP.md) for the order of work.

## Setup

Requires macOS on Apple Silicon and [`uv`](https://docs.astral.sh/uv/getting-started/installation/). `uv` installs the right Python version (3.13, set in `.python-version`) if you don't have it.

```bash
uv sync
```

This creates `.venv` with the project and its development tools installed.

Also install [`exiftool`](https://exiftool.org), which reads the camera data. It isn't a Python package, so `uv` can't install it:

```bash
brew install exiftool
```

## Usage

```bash
uv run photopost run <folder>
```

This starts a run on a folder of game photos. Run it again on the same folder to continue: it goes through every step again, picks up new or changed files, and reuses what it already knows about each photo.

It finds the `.NEF` and `.JPG` files in the folder and in its `NEFs` and `JPGs` subfolders, and ignores any other subfolder. Files with the same name are one photo, and a photo can have just one of the two. It then reads each photo's camera data, such as the capture time and shutter speed, and builds a smaller preview of each photo. Your photo files are only read, never changed.

Previews are kept in `previews` inside the data folder (see [Settings](#settings)) and reused the next time. They take up roughly 1–3 GB per game.

The setup questions, analysis and review aren't built yet.

`uv run photopost --version` shows the installed version.

## Settings

Settings are optional. To change any, create `~/photopost/config.toml`. These are the defaults:

```toml
auto_cull_threshold = 0         # cull without review below this score (0-100)
auto_keep_threshold = 100       # keep without review above this score (0-100)
team_shot_cutoff = 4            # this many identified players or more is a team shot
data_dir = "~/photopost/data"  # where the tool keeps its own data
```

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
