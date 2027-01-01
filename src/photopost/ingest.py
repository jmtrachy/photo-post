"""Find the photos in a game folder and register them in a run.

Photo files are only ever read here.
"""

import hashlib
import os
import unicodedata
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from photopost.store import Photo, Run, Store

# Subfolders that hold originals, compared in lower case. Everything else, such as
# finals, keepers and culled, holds copies that must not count as new photos.
PHOTO_SUBFOLDERS = frozenset({"nefs", "jpgs"})

HASH_THREADS = 4
PROGRESS_INTERVAL = 250  # photos
MAX_LISTED = 10  # names shown per message, so a bad folder can't flood the terminal


class IngestError(Exception):
    """The folder can't be ingested. The message is shown to the user."""


@dataclass(frozen=True, kw_only=True)
class Shot:
    """The files of one photo. At least one of them is set."""

    jpg: Path | None = None
    nef: Path | None = None

    @property
    def kind(self) -> str:
        if self.jpg and self.nef:
            return "NEF+JPG"
        return "JPG only" if self.jpg else "NEF only"


def ingest_photos(store: Store, run: Run) -> None:
    """Make the run's photos match its folder. Safe to repeat."""
    warnings: list[str] = []
    shots = _without_unusable_files(find_shots(run.game_folder), warnings)
    hashed = _hash_shots(shots, warnings)
    if not hashed:
        raise IngestError(
            "\n  ".join(["None of the photos can be read:", *_shortened(warnings)])
        )
    unique = _without_copies(hashed, warnings)
    removed = store.set_run_photos(
        run.id,
        [
            Photo(content_hash=content_hash, jpg_path=shot.jpg, nef_path=shot.nef)
            for content_hash, shot in unique.items()
        ],
    )

    _say(_summary(list(unique.values())))
    if removed:
        _say(
            f"No longer in this run: {_count(removed)}. Any decisions are kept and "
            "apply again if the photos come back."
        )
    for warning in _shortened(warnings):
        _say(f"Warning: {warning}")


def find_shots(folder: Path) -> list[Shot]:
    """Pair the NEF and JPG files in a folder by name, ignoring capitalization."""
    found: dict[tuple[str, str], list[Path]] = {}
    for path in _photo_files(folder):
        # The same accented letter can be stored in two ways. NFC makes them equal.
        name = unicodedata.normalize("NFC", path.stem).casefold()
        found.setdefault((name, path.suffix.lower()), []).append(path)

    clashes = [paths for _, paths in sorted(found.items()) if len(paths) > 1]
    if clashes:
        names = [" and ".join(str(p.relative_to(folder)) for p in c) for c in clashes]
        problem = (
            "Some files have the same name, so it isn't clear which belong together. "
            "Rename or move one of each:"
        )
        raise IngestError("\n  ".join([problem, *_shortened(names)]))
    if not found:
        raise IngestError(
            f"There are no .NEF or .JPG files in {folder} "
            "or its NEFs and JPGs subfolders"
        )

    files = {key: paths[0] for key, paths in found.items()}
    return [
        Shot(jpg=files.get((name, ".jpg")), nef=files.get((name, ".nef")))
        for name in sorted({name for name, _ in files})
    ]


def _photo_files(folder: Path) -> list[Path]:
    files = []
    folders = [folder]
    try:
        for entry in os.scandir(folder):
            if entry.name.lower() in PHOTO_SUBFOLDERS and entry.is_dir():
                folders.append(Path(entry.path))
        for current in folders:
            files += [
                Path(entry.path)
                for entry in os.scandir(current)
                if not entry.name.startswith(".")
                and Path(entry.name).suffix.lower() in (".jpg", ".nef")
                and not entry.is_dir()
            ]
    except OSError as error:
        raise IngestError(f"Can't look for photos in {folder}: {error}") from error
    return sorted(files)


def _without_unusable_files(shots: list[Shot], warnings: list[str]) -> list[Shot]:
    """Drop empty and unreadable files, keeping the other half of a pair."""

    def usable(path: Path | None) -> Path | None:
        if path is None:
            return None
        try:
            with path.open("rb") as file:
                if file.read(1):
                    return path
            warnings.append(f"{path.name} is empty, so it was skipped")
        except OSError as error:
            warnings.append(_unreadable(path, error))
        return None

    checked = [Shot(jpg=usable(shot.jpg), nef=usable(shot.nef)) for shot in shots]
    return [shot for shot in checked if shot.jpg or shot.nef]


def _hash_shots(shots: list[Shot], warnings: list[str]) -> list[tuple[str, Shot]]:
    """Return each shot with its content hash, leaving out any that can't be read."""
    hashed = []
    pool = ThreadPoolExecutor(HASH_THREADS)
    try:
        results = pool.map(_hash_shot, shots)
        for done, (content_hash, shot, problems) in enumerate(results, start=1):
            warnings += problems
            if content_hash:
                hashed.append((content_hash, shot))
            if done % PROGRESS_INTERVAL == 0 and done < len(shots):
                _say(f"Read {done:,} of {_count(len(shots))}")
    finally:
        pool.shutdown(cancel_futures=True)  # so that Ctrl-C stops promptly
    return hashed


def _hash_shot(shot: Shot) -> tuple[str | None, Shot, list[str]]:
    """Hash the JPG, or the NEF if there's no JPG or reading it fails.

    Returns the hash, the shot without any file that failed, and the problems.
    """
    problems = []
    if shot.jpg:
        try:
            return _hash_file(shot.jpg), shot, problems
        except OSError as error:
            problems.append(_unreadable(shot.jpg, error))
    if shot.nef:
        try:
            return _hash_file(shot.nef), Shot(nef=shot.nef), problems
        except OSError as error:
            problems.append(_unreadable(shot.nef, error))
    return None, Shot(), problems


def _hash_file(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _without_copies(
    hashed: list[tuple[str, Shot]], warnings: list[str]
) -> dict[str, Shot]:
    """Key the shots by hash. Of exact copies, keep one that has a NEF."""
    kept: dict[str, Shot] = {}
    for content_hash, shot in sorted(hashed, key=lambda item: item[1].nef is None):
        if content_hash in kept:
            copy, original = (s.jpg or s.nef for s in (shot, kept[content_hash]))
            skipped = (
                f"it and {shot.nef.name} were" if shot.jpg and shot.nef else "it was"
            )
            warnings.append(
                f"{copy.name} is an exact copy of {original.name}, so {skipped} skipped"
            )
        else:
            kept[content_hash] = shot
    return kept


def _summary(shots: list[Shot]) -> str:
    kinds = Counter(shot.kind for shot in shots)
    if len(kinds) == 1:
        return f"{_count(len(shots))} ({shots[0].kind})"
    parts = ", ".join(f"{count:,} {kind}" for kind, count in kinds.most_common())
    return f"{_count(len(shots))}: {parts}"


def _unreadable(path: Path, error: OSError) -> str:
    return f"{path.name} can't be read, so it was skipped: {error.strerror or error}"


def _count(photos: int) -> str:
    return f"{photos:,} photo{'' if photos == 1 else 's'}"


def _shortened(lines: Sequence[str]) -> list[str]:
    if len(lines) <= MAX_LISTED:
        return list(lines)
    return [*lines[:MAX_LISTED], f"… and {len(lines) - MAX_LISTED:,} more"]


def _say(text: str) -> None:
    print(f"      {text}", flush=True)
