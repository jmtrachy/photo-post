from pathlib import Path

import pytest
from PIL import Image

from photopost.analysis import CheckInput, load_findings, run_checks
from photopost.checks import CHECKS
from photopost.exposure import Exposure
from photopost.previews import preview_path
from photopost.store import Photo, Store

GRASS = (90, 130, 60)


def half_and_half(left, right):
    image = Image.new("RGB", (64, 64), left)
    image.paste(right, (32, 0, 64, 64))
    return image


def check(tmp_path, image):
    preview = tmp_path / "preview.jpg"
    image.save(preview, quality=90)
    photo = Photo(content_hash="a", jpg_path=Path("/games/one/a.JPG"))
    [findings] = Exposure().run([CheckInput(photo=photo, preview=preview, found={})])
    return findings


@pytest.mark.parametrize(
    "image",
    [
        Image.new("RGB", (64, 64), GRASS),
        # A lit player against a dark background, as at a night game.
        half_and_half((15, 15, 15), (140, 140, 140)),
        # A white kit that still has detail.
        half_and_half(GRASS, (235, 235, 235)),
    ],
)
def test_normal_photo_passes(tmp_path, image):
    findings = check(tmp_path, image)
    assert all(metric.score >= 50 for metric in findings.metrics.values())
    assert findings.flags == {}


@pytest.mark.parametrize(
    ("level", "reasons"),
    [
        (0, {"underexposed"}),
        (30, {"underexposed"}),
        (225, {"overexposed"}),
        (255, {"overexposed", "clipped_highlights"}),
    ],
)
def test_badly_exposed_photo_is_flagged(tmp_path, level, reasons):
    findings = check(tmp_path, Image.new("RGB", (64, 64), (level,) * 3))
    assert findings.metrics["exposure"].raw_value == pytest.approx(level / 255)
    assert findings.metrics["exposure"].score < 50
    assert findings.flags.keys() == reasons


def test_blown_out_area_is_flagged_in_a_photo_of_normal_brightness(tmp_path):
    findings = check(tmp_path, half_and_half((20, 20, 20), (255, 255, 255)))
    assert findings.metrics["exposure"].score == 100
    assert findings.metrics["clipped_highlights"].raw_value == pytest.approx(0.5)
    assert findings.flags == {"clipped_highlights": 1}


def test_confidence_grows_as_the_photo_gets_darker(tmp_path):
    dark, darker, black = (
        check(tmp_path, Image.new("L", (64, 64), level)).flags["underexposed"]
        for level in (40, 25, 0)
    )
    assert 0.5 < dark < darker < black == 1


@pytest.mark.parametrize("level", [0, 255])
def test_exposure_cannot_reject_a_photo_on_its_own(tmp_path, level):
    """The worst exposure possible gets stored, but only as a reason to look."""
    with Store(tmp_path / "data" / "photopost.db") as store:
        run = store.create_run(Path("/games/one"), {})
        photo = Photo(content_hash="a", jpg_path=Path("/games/one/a.JPG"))
        store.save_photo(run.id, photo)
        preview = preview_path(store.data_dir, "a")
        preview.parent.mkdir(parents=True)
        Image.new("L", (64, 64), level).save(preview)
        run_checks(store, run, [Exposure()])

        metrics = {metric.name: metric for metric in store.list_metrics("a")}
        assert metrics.keys() == {"exposure", "clipped_highlights"}
        assert (metrics["exposure"].score, metrics["exposure"].passed) == (0, False)
        flags = load_findings(store, "a", "exposure 1").flags
        assert flags

    can_reject = {reason for check in CHECKS for reason in check.reject_reasons}
    assert flags.keys() <= Exposure.review_reasons
    assert not Exposure.review_reasons & can_reject
    assert not Exposure.reject_reasons


def test_the_app_runs_it():
    assert any(isinstance(check, Exposure) for check in CHECKS)
