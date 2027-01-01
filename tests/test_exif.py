import shutil
import struct
import subprocess
from base64 import b64decode
from datetime import datetime

import pytest

from photopost import exif
from photopost.exif import ExifError, read_camera_data, read_files
from photopost.store import Exif, Photo, Store

# The smallest image that exiftool accepts: 1 x 1 pixel.
TINY_JPG = b64decode(
    "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAAMCAgICAgMCAgIDAwMDBAYEBAQEBAgGBgUGCQgKCgkICQkK"
    "DA8MCgsOCwkJDRENDg8QEBEQCgwSExIQEw8QEBD/yQALCAABAAEBAREA/8wABgAQEAX/2gAIAQEAAD8A"
    "0s8g/9k="
)
CAMERA_TAGS = (
    "-Model=NIKON Z 8",
    "-DateTimeOriginal=2026:09:05 14:03:07",
    "-SubSecTimeOriginal=05",
    "-OffsetTimeOriginal=-05:00",
    "-ExposureTime=1/2000",
    "-FNumber=2.8",
    "-ISO=800",
    "-FocalLength=200",
    "-Orientation#=6",
)


@pytest.fixture
def game(tmp_path):
    folder = tmp_path / "game"
    folder.mkdir()
    return folder


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "data" / "photopost.db") as store:
        yield store


@pytest.fixture
def run(store, game):
    return store.create_run(game, {})


def make_jpg(path, *tags):
    path.write_bytes(TINY_JPG)
    if tags:
        write_tags(path, *tags)
    return path


def make_nef(path):
    """Write a TIFF laid out like a NEF: a thumbnail first, then the full image."""

    def directory(*entries):
        packed = b"".join(struct.pack("<HHII", *entry) for entry in entries)
        return struct.pack("<H", len(entries)) + packed + bytes(4)

    full_size_offset = 8 + 2 + 4 * 12 + 4
    path.write_bytes(
        b"II*\0"
        + struct.pack("<I", 8)
        + directory(
            (254, 4, 1, 1),
            (256, 4, 1, 160),
            (257, 4, 1, 120),
            (330, 4, 1, full_size_offset),
        )
        + directory((254, 4, 1, 0), (256, 4, 1, 8256), (257, 4, 1, 5504))
    )
    write_tags(path, "-ISO=400")
    return path


def write_tags(path, *tags):
    subprocess.run(
        ["exiftool", "-q", "-overwrite_original", *tags, str(path)], check=True
    )


def register(store, run, *photos):
    for number, files in enumerate(photos):
        store.save_photo(run.id, Photo(content_hash=str(number), **files))


def test_every_field_is_stored(store, run, game):
    register(store, run, {"jpg_path": make_jpg(game / "a.JPG", *CAMERA_TAGS)})
    read_camera_data(store, run)

    assert store.get_exif("0") == Exif(
        shutter_seconds=1 / 2000,
        aperture=2.8,
        iso=800,
        focal_length_mm=200,
        camera_model="NIKON Z 8",
        width=1,
        height=1,
        orientation=6,
    )
    # Camera time: the zone is dropped, and the leading zero of .05 is kept.
    captured_at = store.get_photo("0").captured_at
    assert captured_at == datetime(2026, 9, 5, 14, 3, 7, 50000)


def test_nef_only_photo_has_the_full_image_size(store, run, game):
    register(store, run, {"nef_path": make_nef(game / "a.NEF")})
    read_camera_data(store, run)
    data = store.get_exif("0")
    assert (data.width, data.height, data.iso) == (8256, 5504, 400)


def test_jpg_is_read_rather_than_the_nef(store, run, game):
    files = {"jpg_path": make_jpg(game / "a.JPG"), "nef_path": make_nef(game / "a.NEF")}
    register(store, run, files)
    read_camera_data(store, run)
    assert store.get_exif("0").width == 1
    assert store.get_photo("0").nef_path == files["nef_path"]


def test_image_without_camera_data(store, run, game, capsys):
    register(store, run, {"jpg_path": make_jpg(game / "a.JPG")})
    read_camera_data(store, run)
    assert store.get_exif("0") == Exif(width=1, height=1)
    assert store.get_photo("0").captured_at is None
    assert "Warning: 1 photo without a capture time" in capsys.readouterr().out


def test_unreadable_files_are_warned_about_and_tried_again(store, run, game, capsys):
    (game / "bad.JPG").write_bytes(b"not an image")
    register(
        store,
        run,
        {"jpg_path": make_jpg(game / "good.JPG", *CAMERA_TAGS)},
        {"jpg_path": game / "bad.JPG"},
        {"jpg_path": game / "missing.JPG"},
    )
    read_camera_data(store, run)

    output = capsys.readouterr().out
    assert "Read 1 photo\n" in output
    for name in ("bad.JPG", "missing.JPG"):
        assert f"Warning: no image data could be read from {name}" in output
    assert store.get_exif("1") is None

    make_jpg(game / "bad.JPG")
    read_camera_data(store, run)
    assert store.get_exif("1") is not None


def test_photos_already_read_are_skipped(store, run, game, capsys, monkeypatch):
    register(store, run, {"jpg_path": make_jpg(game / "a.JPG", *CAMERA_TAGS)})
    read_camera_data(store, run)
    monkeypatch.setattr(exif, "read_files", lambda _: pytest.fail("read again"))
    read_camera_data(store, run)
    assert "Nothing new to read" in capsys.readouterr().out


def test_every_batch_is_read(store, run, game, monkeypatch):
    monkeypatch.setattr(exif, "BATCH_SIZE", 2)
    names = ["a.JPG", "b c.JPG", "é.JPG", "-d.JPG", "#e.JPG"]
    register(store, run, *({"jpg_path": make_jpg(game / name)} for name in names))
    read_camera_data(store, run)
    assert all(store.get_exif(str(number)) for number in range(len(names)))


def test_photo_files_are_never_changed(store, run, game):
    path = make_jpg(game / "a.JPG", *CAMERA_TAGS)
    before = (path.read_bytes(), path.stat().st_mtime_ns)
    register(store, run, {"jpg_path": path})
    read_camera_data(store, run)
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert list(game.iterdir()) == [path]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026:09:05 14:03:07", datetime(2026, 9, 5, 14, 3, 7)),
        ("2026:09:05 14:03:07.25", datetime(2026, 9, 5, 14, 3, 7, 250000)),
        ("2026:09:05 14:03:07.1234567Z", datetime(2026, 9, 5, 14, 3, 7, 123456)),
        ("2026:09:05 14:03:07+02:00", datetime(2026, 9, 5, 14, 3, 7)),
        ("0000:00:00 00:00:00", None),
        ("    :  :     :  :  ", None),
        (None, None),
    ],
)
def test_capture_time(text, expected):
    assert exif._capture_time(text) == expected


def test_values_that_are_not_numbers_are_left_out():
    data = exif._camera_data(
        {"ExposureTime": "undef", "FNumber": "inf", "ISO": "", "ImageWidth": 10}
    )
    assert data.exif == Exif(width=10)


def test_exiftool_failure_is_reported(game, monkeypatch, tmp_path):
    fake = tmp_path / "exiftool"
    monkeypatch.setattr(exif, "COMMAND", (str(fake),))
    with pytest.raises(ExifError, match="Can't run exiftool"):
        read_files([game / "a.JPG"])

    fake.write_text("#!/bin/sh\necho broken >&2\nexit 2\n")
    fake.chmod(0o755)
    with pytest.raises(ExifError, match="exiftool failed: broken"):
        read_files([game / "a.JPG"])

    fake.write_text("#!/bin/sh\necho nonsense\n")
    with pytest.raises(ExifError, match="Can't understand"):
        read_files([game / "a.JPG"])


def test_missing_exiftool_has_an_install_hint(monkeypatch):
    exif.check_exiftool()
    monkeypatch.setattr(shutil, "which", lambda _: None)
    with pytest.raises(ExifError, match="brew install exiftool"):
        exif.check_exiftool()
