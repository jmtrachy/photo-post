"""The `photopost` command."""

import argparse
import fcntl
import os
import sqlite3
import sys
from collections.abc import Callable, Sequence
from importlib.metadata import version
from pathlib import Path

from photopost.config import ConfigError, Settings, load_settings
from photopost.exif import ExifError, check_exiftool, read_camera_data
from photopost.ingest import IngestError, ingest_photos
from photopost.store import Run, Store, StoreError

DATABASE_NAME = "photopost.db"  # inside the data_dir setting
MAX_PATH_BYTES = 1024  # the buffer size macOS needs for F_GETPATH


class CommandError(Exception):
    """The command can't go on. The message is shown to the user."""


type Step = Callable[[Store, Run], None]


def _not_built_yet(store: Store, run: Run) -> None:
    print("      Not built yet, skipping.")


# Every step runs again on resume, so each must skip work that's already done.
STEPS: tuple[tuple[str, Step], ...] = (
    ("Setup questions", _not_built_yet),
    ("Ingest photos", ingest_photos),
    ("Read camera data", read_camera_data),
    ("Analyze photos", _not_built_yet),
    ("Review", _not_built_yet),
)


def main(arguments: Sequence[str] | None = None) -> int:
    """Run the command line and return the exit code."""
    options = _parser().parse_args(arguments)
    try:
        run_folder(options.folder, load_settings(), STEPS)
    except (CommandError, ConfigError, ExifError, IngestError, StoreError) as error:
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
    # One transaction, so that two commands at once can't both create a run.
    with store.transaction():
        existing = store.find_run(game_folder)
        if existing is None:
            return _create_run(store, game_folder)

    started = existing.created_at.astimezone()
    print(f"{game_folder} already has run {existing.id}, started {started:%Y-%m-%d}.")
    if _confirm("Resume it?"):
        print(f"Resuming run {existing.id}.")
        return existing
    return _create_run(store, game_folder)


def _create_run(store: Store, game_folder: Path) -> Run:
    run = store.create_run(game_folder, {})  # the setup questions fill in the config
    print(f"Started run {run.id} on {game_folder}.")
    return run


def _confirm(question: str) -> bool:
    """Ask a yes/no question. Enter, or having no one to ask, means yes."""
    if sys.stdin is None:  # started with its input closed
        return True
    while True:
        try:
            answer = input(f"{question} [Y/n] ").strip().lower()
        except EOFError:
            print()
            return True
        if answer in ("", "y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        print("Please answer y or n.")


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
    return parser
