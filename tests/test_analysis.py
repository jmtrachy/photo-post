from pathlib import Path
from typing import ClassVar

import pytest
from PIL import Image, ImageStat

from photopost import analysis, checks, cli
from photopost.analysis import (
    Check,
    Findings,
    Measurement,
    load_findings,
    producer_versions,
    run_checks,
)
from photopost.models import ModelError
from photopost.previews import preview_path
from photopost.store import Box, Detection, Metric, Photo, Store

PERSON = Detection(label="person", confidence=0.9, box=Box(0.1, 0.2, 0.3, 0.4))


class Brightness(Check):
    """The trivial example: how light the preview is."""

    name = "brightness"
    version = "1"
    pass_lines: ClassVar = {"brightness": 50}

    def run(self, photos):
        return [self.measure(photo.preview) for photo in photos]

    def measure(self, preview):
        with Image.open(preview) as image:
            mean = ImageStat.Stat(image.convert("L")).mean[0]
        return Findings(
            metrics={"brightness": Measurement(raw_value=mean, score=mean / 2.55)}
        )


class Fake(Check):
    """Returns the same findings for every photo, and remembers what it was given."""

    def __init__(self, name="fake", findings=None, **attributes):
        self.name = name
        self.version = "1"
        self.findings = findings or Findings()
        self.broken = set()
        self.batches = []
        for attribute, value in attributes.items():
            setattr(self, attribute, value)

    def run(self, photos):
        self.batches.append(photos)
        if self.broken & {photo.photo.content_hash for photo in photos}:
            raise OSError("damaged")
        return [self.findings] * len(photos)

    @property
    def seen(self):
        return [photo.photo.content_hash for batch in self.batches for photo in batch]


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "data" / "photopost.db") as store:
        yield store


@pytest.fixture
def run(store):
    return store.create_run(Path("/games/one"), {})


@pytest.fixture
def add_photo(store, run):
    def add(name, gray=255, preview=True):
        photo = Photo(content_hash=name, jpg_path=Path(f"/games/one/{name}.JPG"))
        store.save_photo(run.id, photo)
        if preview:
            path = preview_path(store.data_dir, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new("L", (8, 8), gray).save(path)

    return add


@pytest.fixture
def photos(add_photo):
    names = ["a", "b", "c"]
    for name in names:
        add_photo(name)
    return names


def test_example_metric_is_stored_for_every_photo(store, run, add_photo, capsys):
    add_photo("light", 255)
    add_photo("dark", 0)
    run_checks(store, run, [Brightness()])

    assert store.list_metrics("light") == [
        Metric(
            name="brightness",
            producer_version="brightness 1",
            raw_value=255,
            score=100,
            passed=True,
        )
    ]
    [dark] = store.list_metrics("dark")
    assert (dark.score, dark.passed) == (0, False)
    assert "brightness: 2 photos" in capsys.readouterr().out


def test_check_is_prepared_only_when_there_is_work(store, run, photos):
    prepared = []
    check = Fake(prepare=prepared.append)
    run_checks(store, run, [check])
    assert prepared == [store.data_dir]
    run_checks(store, run, [check])
    assert len(prepared) == 1


def test_check_that_cant_be_prepared_is_skipped_with_those_that_need_it(
    store, run, photos, capsys
):
    def fail(_):
        raise ModelError("offline")

    broken, dependent = Fake("broken", prepare=fail), Fake("next", needs=["broken"])
    other = Fake("other")
    run_checks(store, run, [broken, dependent, other])
    assert (broken.seen, dependent.seen, other.seen) == ([], [], photos)
    assert "skipped broken. offline" in capsys.readouterr().out


def test_example_metric_runs_through_the_command(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr("builtins.input", lambda q: "" if "Mode" in q else "navy")
    monkeypatch.setattr(checks, "CHECKS", (Brightness(),))
    # The review page would open a browser and wait for Ctrl-C.
    monkeypatch.setattr(cli, "review_photos", lambda store, run: None)
    game = tmp_path / "game"
    game.mkdir()
    Image.new("RGB", (60, 40), "white").save(game / "DSC_0001.JPG")

    assert cli.main(["run", str(game)]) == 0
    assert "brightness: 1 photo\n" in capsys.readouterr().out
    assert cli.main(["run", str(game)]) == 0
    assert "Nothing new to analyze" in capsys.readouterr().out


def test_finished_photos_are_skipped_even_if_nothing_was_found(
    store, run, photos, add_photo, capsys
):
    check = Fake()
    run_checks(store, run, [check])
    check.batches.clear()
    run_checks(store, run, [check])
    assert check.batches == []
    assert "Nothing new to analyze" in capsys.readouterr().out

    add_photo("new")
    run_checks(store, run, [check])
    assert check.seen == ["new"]


def test_new_version_is_redone_with_everything_that_needs_it(store, run, photos):
    people = Fake("people")
    subject = Fake("subject", needs=["people"])
    sharpness = Fake("sharpness", needs=["subject"])
    other = Fake("other")
    checks = [people, subject, sharpness, other]
    run_checks(store, run, checks)
    for check in checks:
        check.batches.clear()

    people.version = "2"
    run_checks(store, run, checks)
    assert [check.seen for check in checks] == [photos, photos, photos, []]


def test_results_of_an_older_version_are_kept(store, run, photos):
    check = Brightness()
    run_checks(store, run, [check])
    check.version = "2"
    run_checks(store, run, [check])
    assert [metric.producer_version for metric in store.list_metrics("a")] == [
        "brightness 1",
        "brightness 2",
    ]


def test_checks_get_the_findings_they_need(store, run, photos):
    findings = Findings(
        metrics={"size": Measurement(raw_value=3, score=40)},
        flags={"small": 0.5},
        detections=[PERSON],
    )
    people = Fake(
        "people", findings, pass_lines={"size": 50}, review_reasons=frozenset({"small"})
    )
    subject = Fake("subject", needs=["people"])
    run_checks(store, run, [subject, people])  # listed in the wrong order

    assert subject.seen == photos
    photo = subject.batches[0][0]
    assert photo.found == {"people": findings}
    assert photo.preview.is_file()


def test_photos_come_in_batches(store, run, photos):
    check = Fake(batch_size=2)
    run_checks(store, run, [check])
    assert [len(batch) for batch in check.batches] == [2, 1]


def test_failing_photo_doesnt_stop_the_others(store, run, photos, capsys):
    check = Fake("people")
    check.broken = {"b"}
    after = Fake("subject", needs=["people"])
    run_checks(store, run, [check, after])

    output = capsys.readouterr().out
    assert "people: 2 photos" in output
    assert "Warning: people failed on b.JPG: OSError: damaged" in output
    assert after.seen == ["a", "c"]

    check.broken = set()
    check.batches.clear()
    after.batches.clear()
    run_checks(store, run, [check, after])
    assert (check.seen, after.seen) == (["b"], ["b"])


@pytest.mark.parametrize(
    ("findings", "message"),
    [
        (Findings(metrics={"m": Measurement(raw_value=1, score=101)}), "Integrity"),
        (Findings(metrics={"m": Measurement(raw_value=float("nan"), score=1)}), "Int"),
        (Findings(metrics={"x": Measurement(raw_value=1, score=1)}), "metric not decl"),
        (Findings(flags={"blurry": 1}), "flag not declared"),
    ],
)
def test_invalid_findings_are_reported_and_not_saved(
    store, run, photos, capsys, findings, message
):
    check = Fake(findings=findings, pass_lines={"m": 50})
    run_checks(store, run, [check])

    assert f"Warning: fake failed on a.JPG: {message}" in (
        capsys.readouterr().out.replace("ValueError: ", "")
    )
    assert load_findings(store, "a", "fake 1") == Findings(detections=[])
    assert store.list_finished(run.id, "fake 1") == set()


def test_wrong_number_of_results_is_reported(store, run, photos, capsys):
    check = Fake()
    check.run = lambda photos: []
    run_checks(store, run, [check])
    assert "0 results for 1 photos" in capsys.readouterr().out


def test_stopping_keeps_the_finished_batches(store, run, photos):
    check = Fake(batch_size=1)
    working = check.run

    def stop_at_c(photos):
        if photos[0].photo.content_hash == "c":
            raise KeyboardInterrupt
        return working(photos)

    check.run = stop_at_c
    with pytest.raises(KeyboardInterrupt):
        run_checks(store, run, [check])
    assert store.list_finished(run.id, "fake 1") == {"a", "b"}


def test_bug_in_a_check_is_not_blamed_on_the_photos(store, run, photos):
    check = Fake()
    check.run = lambda photos: [photo.no_such_thing for photo in photos]
    with pytest.raises(AttributeError):
        run_checks(store, run, [check])


def test_photo_without_a_preview_is_not_analyzed(store, run, add_photo, capsys):
    add_photo("a")
    add_photo("damaged", preview=False)
    check = Fake()
    run_checks(store, run, [check])
    assert check.seen == ["a"]
    assert "Warning: 1 photo without a preview" in capsys.readouterr().out


def test_progress_is_shown(store, run, photos, monkeypatch, capsys):
    monkeypatch.setattr(analysis, "PROGRESS_INTERVAL", 2)
    run_checks(store, run, [Fake(batch_size=1)])
    assert "fake: 2 of 3 photos" in capsys.readouterr().out


def test_flags_only_reject_if_declared(store, run, photos):
    assert Check.reject_reasons == frozenset()
    check = Fake(
        findings=Findings(flags={"elsewhere": 0.8}),
        reject_reasons=frozenset({"elsewhere"}),
    )
    run_checks(store, run, [check])
    [flag] = store.list_flags("a")
    assert (flag.producer, flag.reason, flag.confidence) == ("fake", "elsewhere", 0.8)


@pytest.mark.parametrize(
    ("checks", "message"),
    [
        ([Fake("a"), Fake("a")], "same name"),
        ([Fake("a", needs=["b"])], "unknown checks"),
        ([Fake("a", needs=["b"]), Fake("b", needs=["a"])], "need each other"),
        (
            [Fake("a", pass_lines={"m": 1}), Fake("b", pass_lines={"m": 1})],
            "same metric is declared twice",
        ),
        (
            [
                Fake(review_reasons=frozenset({"r"}), reject_reasons=frozenset({"r"})),
            ],
            "same flag is declared twice",
        ),
    ],
)
def test_checks_that_dont_fit_together_are_refused(checks, message):
    with pytest.raises(ValueError, match=message):
        producer_versions(checks)
