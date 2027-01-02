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

The first time, it asks about the game: your team, the kit colors of its field players, its keeper and the opponent, and the mode.

- **Learning mode** has you review every photo.
- **Get it done mode** also asks for two scores: photos below the first are culled without review, and photos above the second are kept without review.

Press Enter to accept the answer in brackets, which comes from the last game you set up. Running the folder again shows its answers without asking. To change them:

```bash
uv run photopost run <folder> --setup
```

It finds the `.NEF` and `.JPG` files in the folder and in its `NEFs` and `JPGs` subfolders, and ignores any other subfolder. Files with the same name are one photo, and a photo can have just one of the two. It then reads each photo's camera data, such as the capture time and shutter speed, groups photos taken within 0.75 seconds of each other into bursts, and builds a smaller preview of each photo. Your photo files are only read, never changed.

Previews are kept in `previews` inside the data folder (see [Settings](#settings)) and reused the next time. They take up roughly 1–3 GB per game.

Last, it opens a page in your browser to review the photos, one at a time in shooting order. It starts at the first photo without a decision, and shows which burst each photo belongs to. Use the keyboard:

| Key | Action |
|---|---|
| `K` | Keep |
| `X` | Cull |
| `D` | Cull as duplicate: a good photo, but a similar one is better |
| `U` | Undo: go back to the last photo you marked and clear its decision |
| `→` `←` | Next and previous photo |

Each decision is saved right away, and marking a photo only records the decision. Nothing is moved, copied or deleted. Press Ctrl-C in the terminal when you're finished, and run the same command again to continue later. The page is only available on your Mac, while the command is running.

The step that analyzes photos has two checks so far.

**Exposure** flags photos that look too dark, too bright or blown out to white. A flag only asks for a look and never culls a photo, because a dark JPG may be fine once its NEF is edited. Flags are stored, but the review page doesn't show them yet.

**People and the ball** are found in each photo, for later checks to use. The review page doesn't show them yet, but you can [draw them on copies](#checking-what-was-found). The first time, this downloads a 53 MB model into `models` inside the data folder, so it needs an internet connection. Without one, it's skipped until the next run. After that it works offline.

`uv run photopost --version` shows the installed version.

## Settings

Settings are optional. To change any, create `~/photopost/config.toml`. These are the defaults:

```toml
auto_cull_threshold = 0         # cull without review below this score (0-100)
auto_keep_threshold = 100       # keep without review above this score (0-100)
team_shot_cutoff = 4            # this many identified players or more is a team shot
burst_gap_seconds = 0.75        # photos at most this far apart are one burst
data_dir = "~/photopost/data"  # where the tool keeps its own data
```

The two thresholds are only the suggested answers the first time you choose get it done mode. After that, your last answers are suggested.

Bursts are worked out again on every run, so a new `burst_gap_seconds` applies the next time you run a game. Raise it if one play is split into several bursts, and lower it if separate plays end up in one.

## Checking what was found

To see the people and balls it found in a game, draw the boxes on copies of its previews. Give a new folder for the copies:

```bash
uv run tools/draw_detections.py <folder> <new folder>
```

People are red, balls are yellow, and boxes it's unsure about are gray.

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
