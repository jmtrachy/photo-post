"""Build the preview cache: one smaller, upright JPEG of every photo.

Photo files are only ever read here. Previews are written to the data folder.
"""

import io
import os
import struct
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

from photopost.exif import read_embedded_jpg
from photopost.store import Photo, Run, Store
from photopost.terminal import count_photos, say, shortened

PREVIEW_SIZE = 2048  # pixels on the long edge
QUALITY = 90
THREADS = 8  # Pillow decodes and resizes outside Python's global lock
PROGRESS_INTERVAL = 250  # photos

ORIENTATION_TAG = 0x0112
UPRIGHT = 1
# What turns an image with each EXIF orientation upright.
TRANSPOSE = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}

# What Pillow raises for a damaged file.
DAMAGED = (
    OSError,
    SyntaxError,
    ValueError,
    struct.error,
    Image.DecompressionBombError,
)


class PreviewError(Exception):
    """Previews can't be saved. The message is shown to the user."""


class _UnusableError(Exception):
    """One photo can't have a preview. The message says why."""


def preview_path(data_dir: Path, photo_hash: str) -> Path:
    """Return where a photo's preview is, if it has one.

    The size is part of the path, so that changing it can't reuse old previews.
    """
    folder = data_dir / "previews" / str(PREVIEW_SIZE) / photo_hash[:2]
    return folder / f"{photo_hash}.jpg"


def build_previews(store: Store, run: Run) -> None:
    """Build the preview of every photo in the run that doesn't have one yet.

    A photo is identified by its content, so its preview never goes out of date.
    """
    photos = [
        photo
        for photo in store.list_photos(run.id)
        if not preview_path(store.data_dir, photo.content_hash).exists()
    ]
    if not photos:
        say("Nothing new to build")
        return

    # The database can only be used from this thread, so look these up first.
    orientations = [_nef_orientation(store, photo) for photo in photos]
    paths = [preview_path(store.data_dir, photo.content_hash) for photo in photos]
    problems = []
    pool = ThreadPoolExecutor(THREADS)
    try:
        results = pool.map(_build, photos, orientations, paths)
        for done, problem in enumerate(results, start=1):
            if problem:
                problems.append(problem)
            if done % PROGRESS_INTERVAL == 0 and done < len(photos):
                say(f"Built {done:,} of {count_photos(len(photos))}")
    finally:
        pool.shutdown(cancel_futures=True)  # so that Ctrl-C stops promptly

    say(f"Built {count_photos(len(photos) - len(problems))}")
    for problem in shortened(problems):
        say(f"Warning: no preview of {problem}")


def _nef_orientation(store: Store, photo: Photo) -> int | None:
    """Return a NEF-only photo's orientation, or None if it hasn't been read."""
    if photo.jpg_path:
        return None  # the JPG has its own
    exif = store.get_exif(photo.content_hash)
    return (exif.orientation or UPRIGHT) if exif else None


def _build(photo: Photo, nef_orientation: int | None, path: Path) -> str | None:
    """Build one preview. Return the problem if the photo can't have one."""
    try:
        if photo.jpg_path:
            preview = _render(photo.jpg_path)
        else:
            preview = _render_nef(photo.nef_path, nef_orientation)
    except _UnusableError as error:
        return f"{(photo.jpg_path or photo.nef_path).name}: {error}"
    _save(preview, path)
    return None


def _render_nef(path: Path, orientation: int | None) -> bytes:
    # Guessing could leave the photo on its side for good.
    if orientation is None:
        raise _UnusableError("its camera data couldn't be read")
    jpg = read_embedded_jpg(path)
    if jpg is None:
        raise _UnusableError("the NEF has no JPG inside that can be read")
    return _render(io.BytesIO(jpg), orientation, smallest=PREVIEW_SIZE)


def _render(
    source: Path | io.BytesIO, orientation: int | None = None, smallest: int = 1
) -> bytes:
    """Return the preview of a JPG. Its own orientation is used if none is given."""
    try:
        with Image.open(source, formats=["JPEG"]) as image:
            if max(image.size) < smallest:
                raise _UnusableError("the JPG inside the NEF is too small")
            if orientation is None:
                orientation = image.getexif().get(ORIENTATION_TAG, UPRIGHT)
            profile = image.info.get("icc_profile")
            # This never enlarges, and decodes only as much detail as it needs.
            image.thumbnail((PREVIEW_SIZE, PREVIEW_SIZE), Image.Resampling.LANCZOS)
            preview = image
            if preview.mode != "RGB":
                preview = preview.convert("RGB")
                profile = None  # it describes the old mode
            if orientation in TRANSPOSE:
                preview = preview.transpose(TRANSPOSE[orientation])
            output = io.BytesIO()
            preview.save(output, "JPEG", quality=QUALITY, icc_profile=profile)
            return output.getvalue()
    except DAMAGED as error:
        reason = getattr(error, "strerror", None) or "the image is damaged"
        raise _UnusableError(reason) from error


def _save(preview: bytes, path: Path) -> None:
    """Write the file under another name first, so a preview is never half written."""
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            temporary.write_bytes(preview)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    except OSError as error:  # such as a full disk, which would fail for every photo
        raise PreviewError(f"Can't save previews in {path.parent}: {error}") from error
