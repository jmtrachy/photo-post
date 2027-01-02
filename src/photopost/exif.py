"""Read camera data from photo files with exiftool.

Photo files are only ever read here.
"""

import binascii
import json
import math
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime
from itertools import batched
from pathlib import Path
from typing import Any

from photopost.store import Exif, Photo, Run, Store
from photopost.terminal import count_photos, say, shortened

BATCH_SIZE = 100  # files per exiftool process, since starting one is slow
PROCESSES = 6

COMMAND = (
    "exiftool",
    *("-config", ""),  # ignore the user's own exiftool settings
    "-json",
    "-n",  # numbers instead of text such as "1/2000"
    "-fast2",  # skip the maker notes, which aren't needed here
    # This one is text, so unlike SubSecTimeOriginal it can't lose a leading zero.
    "-Composite:SubSecDateTimeOriginal",
    "-EXIF:DateTimeOriginal",
    "-EXIF:ExposureTime",
    "-EXIF:FNumber",
    "-EXIF:ISO",
    "-EXIF:FocalLength",
    "-EXIF:Model",
    "-EXIF:Orientation",
    "-ImageWidth",
    "-ImageHeight",
)
EMBEDDED_JPG_OPTIONS = (
    *("-config", ""),
    "-json",
    "-b",  # the images themselves, as base64
    "-a",  # all of them, even if several have the same name
    "-G1",  # which then need the group to tell them apart
    "-Preview:All",
)


class ExifError(Exception):
    """Camera data can't be read. The message is shown to the user."""


@dataclass(frozen=True, kw_only=True)
class CameraData:
    exif: Exif
    captured_at: datetime | None


def check_exiftool() -> None:
    """Raise unless exiftool is installed."""
    if shutil.which(COMMAND[0]) is None:
        raise ExifError(
            "exiftool isn't installed. Install it with: brew install exiftool"
        )


def read_camera_data(store: Store, run: Run) -> None:
    """Store the camera data of every photo in the run that doesn't have it yet.

    A photo is identified by its content, so its camera data never changes.
    """
    photos = [
        photo
        for photo in store.list_photos(run.id)
        if store.get_exif(photo.content_hash) is None
    ]
    if not photos:
        say("Nothing new to read")
        return

    unreadable = []
    without_time = 0
    pool = ThreadPoolExecutor(PROCESSES)
    try:
        for batch, found in pool.map(_read_batch, batched(photos, BATCH_SIZE)):
            with store.transaction():
                for photo in batch:
                    data = found.get(_file(photo))
                    if data is None:
                        unreadable.append(_file(photo).name)
                        continue
                    store.save_photo(
                        run.id, replace(photo, captured_at=data.captured_at)
                    )
                    store.save_exif(photo.content_hash, data.exif)
                    without_time += data.captured_at is None
    finally:
        pool.shutdown(cancel_futures=True)  # so that Ctrl-C stops promptly

    say(f"Read {count_photos(len(photos) - len(unreadable))}")
    if without_time:
        say(f"Warning: {count_photos(without_time)} without a capture time")
    for name in shortened(unreadable):
        say(f"Warning: no image data could be read from {name}")


def _file(photo: Photo) -> Path:
    return photo.jpg_path or photo.nef_path


def _read_batch(
    photos: tuple[Photo, ...],
) -> tuple[tuple[Photo, ...], dict[Path, CameraData]]:
    return photos, read_files([_file(photo) for photo in photos])


def read_files(paths: list[Path]) -> dict[Path, CameraData]:
    """Read several files at once, leaving out any that aren't readable images."""
    return {
        Path(entry["SourceFile"]): _camera_data(entry)
        for entry in _run_exiftool([*COMMAND, *map(str, paths)])
        if "ImageWidth" in entry
    }


def read_embedded_jpg(path: Path) -> bytes | None:
    """Return the largest JPG inside a NEF, or None if there isn't one."""
    command = [COMMAND[0], *EMBEDDED_JPG_OPTIONS, str(path)]
    images = [
        binascii.a2b_base64(value.removeprefix("base64:"))
        for entry in _run_exiftool(command)
        for value in entry.values()
        if isinstance(value, str) and value.startswith("base64:")
    ]
    return max(images, key=len, default=None)


def _run_exiftool(command: list[str]) -> list[dict[str, Any]]:
    """Return what it found in each file, leaving out files it can't read."""
    try:
        # The paths are absolute, so none can be mistaken for an option.
        result = subprocess.run(command, capture_output=True, check=False)
    except OSError as error:
        raise ExifError(f"Can't run exiftool: {error}") from error
    # It exits with 1 if any file failed, and prints nothing if all of them did.
    if result.returncode not in (0, 1):
        problem = result.stderr.decode(errors="replace").strip()
        raise ExifError(f"exiftool failed: {problem or result.returncode}")
    if not result.stdout.strip():
        return []
    try:
        return json.loads(result.stdout.decode(errors="replace"))
    except json.JSONDecodeError as error:
        raise ExifError(f"Can't understand exiftool's output: {error}") from error


def _camera_data(entry: dict[str, Any]) -> CameraData:
    model = str(entry.get("Model", "")).strip()
    return CameraData(
        exif=Exif(
            shutter_seconds=_number(entry.get("ExposureTime")),
            aperture=_number(entry.get("FNumber")),
            iso=_whole(entry.get("ISO")),
            focal_length_mm=_number(entry.get("FocalLength")),
            camera_model=model or None,
            width=_whole(entry.get("ImageWidth")),
            height=_whole(entry.get("ImageHeight")),
            orientation=_whole(entry.get("Orientation")),
        ),
        captured_at=_capture_time(
            entry.get("SubSecDateTimeOriginal") or entry.get("DateTimeOriginal")
        ),
    )


def _capture_time(text: Any) -> datetime | None:
    """Parse `2026:09:05 14:03:07.25-05:00` as camera time, without the zone."""
    match = re.match(
        r"(\d{4}:\d\d:\d\d \d\d:\d\d:\d\d)(?:\.(\d{1,6}))?", str(text or "")
    )
    if match is None:
        return None
    try:
        whole_seconds = datetime.strptime(match[1], "%Y:%m:%d %H:%M:%S")
    except ValueError:  # a camera without a set clock writes zeros
        return None
    return whole_seconds.replace(microsecond=int((match[2] or "").ljust(6, "0")))


def _number(value: Any) -> float | None:
    """Return a real number, or None for exiftool's text such as `undef`."""
    if isinstance(value, int | float) and math.isfinite(value):
        return value
    return None


def _whole(value: Any) -> int | None:
    number = _number(value)
    return None if number is None else int(number)
