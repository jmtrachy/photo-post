"""The `photopost` command."""

import argparse
import fcntl
import os
import sqlite3
import sys
from collections.abc import Callable, Sequence
from functools import partial
from importlib.metadata import version
from pathlib import Path

from photopost.bursts import group_bursts
from photopost.checks import analyze_photos
from photopost.config import ConfigError, Settings, load_settings
from photopost.exif import ExifError, check_exiftool, read_camera_data
from photopost.ingest import IngestError, ingest_photos
from photopost.previews import PreviewError, build_previews
from photopost.setup import SetupError, set_up_run
from photopost.store import Run, Store, StoreError
from photopost.viewer import review_photos

DATABASE_NAME = "photopost.db"  # inside the data_dir setting
MAX_PATH_BYTES = 1024  # the buffer size macOS needs for F_GETPATH


class CommandError(Exception):
    """The command can't go on. The message is shown to the user."""


type Step = Callable[[Store, Run], None]


def steps(settings: Settings, *, change_setup: bool = False) -> list[tuple[str, Step]]:
    """Return every step of a run, in order.

    They all run again on resume, so each must skip work that's already done.
    """
    setup = partial(set_up_run, settings=settings, change=change_setup)
    group = partial(group_bursts, gap_seconds=settings.burst_gap_seconds)
    return [
        ("Setup questions", setup),
        ("Ingest photos", ingest_photos),
        ("Read camera data", read_camera_data),
        ("Group bursts", group),
        ("Build previews", build_previews),
        ("Analyze photos", analyze_photos),
        ("Review", review_photos),
    ]


def main(arguments: Sequence[str] | None = None) -> int:
    """Run the command line and return the exit code."""
    options = _parser().parse_args(arguments)
    try:
        settings = load_settings()
        all_steps = steps(settings, change_setup=options.setup)
        run_folder(options.folder, settings, all_steps)
    except (
        CommandError,
        ConfigError,
        ExifError,
        IngestError,
        PreviewError,
        SetupError,
        StoreError,
    ) as error:
        print(f"photopost: {error}", file=sys.stderr)
        return 1
    except sqlite3.OperationalError as error:  # locked by another program, disk full
        print(f"photopost: The database can't be used: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped. Run the same command again to continue.", file=sys.stderr)
        return 130
    return 0


def run_folder(
    folder: Path, settings: Settings, steps: Sequence[tuple[str, Step]]
) -> None:
    """Start or resume the run on a game folder and take it through every step."""
    check_exiftool()
    game_folder = real_path(folder)
    with Store(settings.data_dir / DATABASE_NAME) as store:
        run = _start_or_resume(store, game_folder)
        for number, (name, step) in enumerate(steps, start=1):
            print(f"[{number}/{len(steps)}] {name}", flush=True)
            step(store, run)
            run = store.get_run(run.id)  # the step may have changed its config
        print("Done.")


def real_path(folder: Path) -> Path:
    """Return the one path that identifies a folder, however it was typed.

    macOS reports it with links followed and with the capitalization on disk,
    which `Path.resolve` leaves as typed.
    """
    try:
        descriptor = os.open(folder.expanduser(), os.O_RDONLY | os.O_DIRECTORY)
    except NotADirectoryError:
        raise CommandError(f"{folder} is a file, not a folder") from None
    except FileNotFoundError:
        raise CommandError(f"There is no folder {folder}") from None
    except (OSError, RuntimeError) as error:
        raise CommandError(f"Can't open the folder {folder}: {error}") from error
    try:
        path = fcntl.fcntl(descriptor, fcntl.F_GETPATH, bytes(MAX_PATH_BYTES))
    finally:
        os.close(descriptor)
    return Path(os.fsdecode(path.rstrip(b"\0")))


def _start_or_resume(store: Store, game_folder: Path) -> Run:
    """Return the folder's run. Each game folder has one, used every time."""
    # One transaction, so that two commands at once can't both create a run.
    with store.transaction():
        run = store.find_run(game_folder)
        if run is not None:
            started = run.created_at.astimezone()
            print(f"Continuing {game_folder}, started {started:%Y-%m-%d}.")
            return run
        run = store.create_run(game_folder, {})  # the setup questions fill this in
    print(f"Started {game_folder}.")
    return run


def _folder(text: str) -> Path:
    # Path("") is the current folder, so an unset shell variable would run there.
    if not text.strip():
        raise argparse.ArgumentTypeError("the folder can't be empty")
    return Path(text)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="photopost",
        description="Cull, score and name post-game soccer photos.",
    )
    parser.add_argument(
        "--version", action="version", version=f"photopost {version('photopost')}"
    )
    commands = parser.add_subparsers(metavar="command", required=True)
    run = commands.add_parser(
        "run",
        help="start or resume a run on a game folder",
        description="Start a run on a game folder, or resume the one it has.",
    )
    run.add_argument("folder", type=_folder, help="the folder with the game's photos")
    run.add_argument(
        "--setup",
        action="store_true",
        help="ask the setup questions again, to change a game's answers",
    )
    return parser
