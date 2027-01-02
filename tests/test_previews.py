import io
import os
import struct

import pytest
from PIL import Image, ImageCms

from photopost import previews
from photopost.previews import PreviewError, build_previews, preview_path
from photopost.store import Exif, Photo, Store

RED, BLUE = (255, 0, 0), (0, 0, 255)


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


def jpg_bytes(size=(3000, 2000), mode="RGB", **options):
    """Return a JPG that's red in its top left quarter and blue elsewhere."""
    image = Image.new("RGB", size, BLUE)
    image.paste(RED, (0, 0, size[0] // 2, size[1] // 2))
    output = io.BytesIO()
    image.convert(mode).save(output, "JPEG", **options)
    return output.getvalue()


def make_jpg(path, orientation=None, **options):
    if orientation:
        exif = Image.Exif()
        exif[previews.ORIENTATION_TAG] = orientation
        options["exif"] = exif
    path.write_bytes(jpg_bytes(**options))
    return path


def make_nef(path, *embedded):
    """Write a TIFF laid out like a NEF, with each JPG in a directory of its own."""

    def directory(*entries):
        packed = b"".join(struct.pack("<HHII", *entry) for entry in entries)
        return struct.pack("<H", len(entries)) + packed + bytes(4)

    make = b"NIKON CORPORATION\0"
    make_offset = 8 + len(directory(*[(0, 0, 0, 0)] * 4))
    pointers_offset = make_offset + len(make)
    # Two or more pointers don't fit in the entry itself, so pad to two.
    count = max(len(embedded), 2)
    position = pointers_offset + 4 * count
    pointers, body = [], b""
    for image in embedded:
        pointers.append(position + len(body))
        start = position + len(body) + len(directory(*[(0, 0, 0, 0)] * 4))
        body += directory(
            (254, 4, 1, 1), (259, 3, 1, 6), (513, 4, 1, start), (514, 4, 1, len(image))
        )
        body += image
    main = directory(
        (254, 4, 1, 1),
        (256, 4, 1, 160),
        (271, 2, len(make), make_offset),
        (330, 4, len(embedded), pointers_offset if len(embedded) > 1 else pointers[0])
        if embedded
        else (257, 4, 1, 120),
    )
    packed = struct.pack(f"<{count}I", *pointers, *[0] * (count - len(pointers)))
    header = b"II*\0" + struct.pack("<I", 8)
    path.write_bytes(header + main + make + packed + body)
    return path


def register(store, run, *photos):
    for number, files in enumerate(photos):
        store.save_photo(run.id, Photo(content_hash=f"{number:064}", **files))


def open_preview(store, number=0):
    with Image.open(preview_path(store.data_dir, f"{number:064}")) as image:
        image.load()
        return image


def red_corner(image):
    """Return which corner is red, as (is right, is bottom)."""
    width, height = image.size
    for right in (False, True):
        for bottom in (False, True):
            x = width * 3 // 4 if right else width // 4
            y = height * 3 // 4 if bottom else height // 4
            red, _, blue = image.getpixel((x, y))
            if red > blue:
                return right, bottom
    return None


def test_preview_is_a_smaller_jpg_in_the_data_folder(store, run, game, tmp_path):
    register(store, run, {"jpg_path": make_jpg(game / "a.JPG")})
    build_previews(store, run)

    name = f"{0:064}"
    expected = tmp_path / "data" / "previews" / "2048" / "00" / f"{name}.jpg"
    assert preview_path(store.data_dir, name) == expected
    assert list(expected.parent.iterdir()) == [expected]
    image = open_preview(store)
    assert (image.format, image.mode, image.size) == ("JPEG", "RGB", (2048, 1365))


def test_small_photo_is_not_enlarged(store, run, game):
    register(store, run, {"jpg_path": make_jpg(game / "a.JPG", size=(300, 200))})
    build_previews(store, run)
    assert open_preview(store).size == (300, 200)


@pytest.mark.parametrize(
    ("orientation", "corner"),
    [
        (1, (False, False)),
        (2, (True, False)),
        (3, (True, True)),
        (4, (False, True)),
        (5, (False, False)),
        (6, (True, False)),
        (7, (True, True)),
        (8, (False, True)),
    ],
)
def test_preview_is_upright(store, run, game, orientation, corner):
    photo = make_jpg(game / "a.JPG", orientation=orientation, size=(300, 200))
    register(store, run, {"jpg_path": photo})
    build_previews(store, run)

    image = open_preview(store)
    assert image.size == ((200, 300) if orientation >= 5 else (300, 200))
    assert red_corner(image) == corner
    # Left in, the orientation would make viewers turn it a second time.
    assert previews.ORIENTATION_TAG not in image.getexif()


def test_color_profile_is_kept(store, run, game):
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    register(store, run, {"jpg_path": make_jpg(game / "a.JPG", icc_profile=profile)})
    build_previews(store, run)
    assert open_preview(store).info["icc_profile"] == profile


@pytest.mark.parametrize("mode", ["L", "CMYK"])
def test_other_color_modes_become_rgb(store, run, game, mode):
    photo = make_jpg(game / "a.JPG", mode=mode, icc_profile=b"for the old mode")
    register(store, run, {"jpg_path": photo})
    build_previews(store, run)
    image = open_preview(store)
    assert image.mode == "RGB"
    assert "icc_profile" not in image.info


def test_nef_only_photo_uses_its_largest_jpg_and_orientation(store, run, game):
    nef = make_nef(game / "a.NEF", jpg_bytes((160, 120)), jpg_bytes())
    register(store, run, {"nef_path": nef})
    store.save_exif(f"{0:064}", Exif(orientation=6))
    build_previews(store, run)
    image = open_preview(store)
    assert image.size == (1365, 2048)
    assert red_corner(image) == (True, False)


def test_jpg_is_used_rather_than_the_nef(store, run, game):
    (game / "a.NEF").write_bytes(b"not a NEF")
    files = {"jpg_path": make_jpg(game / "a.JPG"), "nef_path": game / "a.NEF"}
    register(store, run, files)
    build_previews(store, run)
    assert open_preview(store).size == (2048, 1365)


def test_nef_without_a_usable_jpg(store, run, game, capsys):
    small = make_nef(game / "s.NEF", jpg_bytes((640, 424)))
    empty = make_nef(game / "e.NEF")
    unread = make_nef(game / "u.NEF", jpg_bytes())
    register(store, run, *({"nef_path": path} for path in (small, empty, unread)))
    store.save_exif(f"{0:064}", Exif())
    store.save_exif(f"{1:064}", Exif())
    build_previews(store, run)

    output = capsys.readouterr().out
    assert "Built 0 photos" in output
    assert "no preview of s.NEF: the JPG inside the NEF is too small" in output
    assert "no preview of e.NEF: the NEF has no JPG inside" in output
    assert "no preview of u.NEF: its camera data couldn't be read" in output


def test_damaged_photos_are_warned_about_and_tried_again(store, run, game, capsys):
    (game / "bad.JPG").write_bytes(b"not an image")
    (game / "cut.JPG").write_bytes(jpg_bytes()[:5000])
    # An orientation with too many values makes Pillow raise an IndexError.
    tag = struct.pack(">HHI", previews.ORIENTATION_TAG, 3, 1)
    photo = make_jpg(game / "exif.JPG", orientation=6).read_bytes()
    assert tag in photo
    too_many = struct.pack(">HHI", previews.ORIENTATION_TAG, 3, 3)
    (game / "exif.JPG").write_bytes(photo.replace(tag, too_many))
    names = ("good.JPG", "bad.JPG", "cut.JPG", "missing.JPG", "exif.JPG")
    make_jpg(game / "good.JPG")
    register(store, run, *({"jpg_path": game / name} for name in names))
    build_previews(store, run)

    output = capsys.readouterr().out
    assert "Built 1 photo\n" in output
    assert "no preview of bad.JPG: the image is damaged" in output
    assert "no preview of cut.JPG: the image is damaged" in output
    assert "no preview of exif.JPG: the image is damaged" in output
    assert "no preview of missing.JPG: No such file or directory" in output
    assert not preview_path(store.data_dir, f"{1:064}").exists()

    make_jpg(game / "bad.JPG")
    build_previews(store, run)
    assert open_preview(store, 1).size == (2048, 1365)


def test_existing_previews_are_reused(store, run, game, capsys, monkeypatch):
    register(store, run, {"jpg_path": make_jpg(game / "a.JPG")})
    build_previews(store, run)
    monkeypatch.setattr(previews, "_build", lambda *_: pytest.fail("built again"))
    build_previews(store, run)
    assert "Nothing new to build" in capsys.readouterr().out


def test_only_missing_previews_are_built(store, run, game, capsys):
    names = ("a.JPG", "b.JPG", "c.JPG")
    photos = [{"jpg_path": make_jpg(game / name, size=(30, 20))} for name in names]
    register(store, run, *photos)
    build_previews(store, run)
    preview_path(store.data_dir, f"{1:064}").unlink()
    capsys.readouterr()
    build_previews(store, run)
    assert "Built 1 photo\n" in capsys.readouterr().out
    assert open_preview(store, 1).size == (30, 20)


def test_failed_write_stops_and_leaves_nothing_behind(store, run, game, monkeypatch):
    def full(*_):
        raise OSError(28, "No space left on device")

    register(store, run, {"jpg_path": make_jpg(game / "a.JPG")})
    monkeypatch.setattr("pathlib.Path.replace", full)
    with pytest.raises(PreviewError, match="No space left"):
        build_previews(store, run)
    folder = preview_path(store.data_dir, f"{0:064}").parent
    assert os.listdir(folder) == []


def test_photo_files_are_never_changed(store, run, game):
    jpg = make_jpg(game / "a.JPG", orientation=6)
    nef = make_nef(game / "b.NEF", jpg_bytes())
    register(store, run, {"jpg_path": jpg}, {"nef_path": nef})
    store.save_exif(f"{1:064}", Exif())
    before = [(path.read_bytes(), path.stat().st_mtime_ns) for path in (jpg, nef)]
    build_previews(store, run)
    assert open_preview(store, 1).size == (2048, 1365)
    after = [(path.read_bytes(), path.stat().st_mtime_ns) for path in (jpg, nef)]
    assert after == before
    assert sorted(game.iterdir()) == [jpg, nef]
