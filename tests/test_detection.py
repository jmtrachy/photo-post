import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch
from PIL import Image

from photopost import checks, detection
from photopost.analysis import CheckInput, producer_versions, run_checks
from photopost.detection import BALL, PERSON, ObjectDetector, best_device
from photopost.models import ModelError, model_path
from photopost.previews import preview_path
from photopost.store import Box, Detection, Photo, Store

TOOL = Path(__file__).parent.parent / "tools" / "draw_detections.py"


class FakeYolo:
    """Finds the same person and ball in every photo."""

    def __init__(self):
        self.calls = []

    def predict(self, images, **options):
        self.calls.append((images, options))
        boxes = SimpleNamespace(
            cls=torch.tensor([0.0, 32.0]),
            conf=torch.tensor([0.75, 0.125]),
            xyxyn=torch.tensor([[0.25, 0.125, 0.5, 1.0], [0.5, 0.75, 0.625, 0.875]]),
        )
        return [SimpleNamespace(boxes=boxes) for _ in images]


FOUND = [
    Detection(label=PERSON, confidence=0.75, box=Box(0.25, 0.125, 0.25, 0.875)),
    Detection(label=BALL, confidence=0.125, box=Box(0.5, 0.75, 0.125, 0.125)),
]


@pytest.fixture
def yolo():
    return FakeYolo()


@pytest.fixture
def detector(yolo, monkeypatch):
    """A detector that doesn't download or load the real model."""
    monkeypatch.setattr(detection, "model_path", lambda data_dir, model: "model")
    monkeypatch.setattr(detection, "_import_yolo", lambda data_dir: lambda path: yolo)
    return ObjectDetector()


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "data" / "photopost.db") as store:
        yield store


@pytest.fixture
def run(store):
    """A run with two photos."""
    run = store.create_run(Path("/games/one"), {})
    for name in ("a", "b"):
        photo = Photo(content_hash=name, jpg_path=Path(f"/games/one/DSC_{name}.JPG"))
        store.save_photo(run.id, photo)
        path = preview_path(store.data_dir, name)
        path.parent.mkdir(parents=True)
        Image.new("RGB", (160, 80), "green").save(path)
    return run


def test_people_and_balls_are_stored_for_every_photo(store, run, detector, yolo):
    run_checks(store, run, [detector])

    version = producer_versions([detector])["objects"]
    for name in ("a", "b"):
        assert store.list_detections(name, version) == FOUND
    [(images, options)] = yolo.calls
    assert [image.size for image in images] == [(160, 80)] * 2
    assert options["device"] == best_device()
    assert options["classes"] == [0, 32]


def test_second_run_detects_nothing_again(store, run, detector, yolo):
    run_checks(store, run, [detector])
    run_checks(store, run, [detector])
    assert len(yolo.calls) == 1


def test_damaged_preview_doesnt_stop_the_others(store, run, detector, capsys):
    preview_path(store.data_dir, "a").write_bytes(b"broken")
    run_checks(store, run, [detector])

    version = producer_versions([detector])["objects"]
    assert store.list_finished(run.id, version) == {"b"}
    assert "objects failed on DSC_a.JPG" in capsys.readouterr().out


@pytest.mark.parametrize(("available", "device"), [(True, "mps"), (False, "cpu")])
def test_gpu_is_used_if_there_is_one(monkeypatch, available, device):
    monkeypatch.setattr(torch.backends.mps, "is_available", lambda: available)
    assert best_device() == device


def test_app_runs_every_check():
    assert [check.name for check in checks.CHECKS] == ["exposure", "objects"]


def test_photos_of_different_shapes_are_kept_apart(store, run, detector, yolo):
    """A batch of mixed shapes would change what's found in each photo."""
    photos = []
    for number, size in enumerate([(160, 80), (80, 160), (160, 80)]):
        path = store.data_dir / f"{number}.jpg"
        Image.new("RGB", size).save(path)
        photo = Photo(content_hash=str(number), jpg_path=path)
        photos.append(CheckInput(photo=photo, preview=path, found={}))

    def predict(images, **_):
        """Report a box as wide as the image, to tell the photos apart."""
        yolo.calls.append([image.size for image in images])
        return [
            SimpleNamespace(
                boxes=SimpleNamespace(
                    cls=torch.tensor([0.0]),
                    conf=torch.tensor([0.5]),
                    xyxyn=torch.tensor([[0.0, 0.0, image.width / 160, 1.0]]),
                )
            )
            for image in images
        ]

    yolo.predict = predict
    detector.prepare(store.data_dir)
    findings = detector.run(photos)
    assert yolo.calls == [[(160, 80)] * 2, [(80, 160)]]
    assert [found.detections[0].box.width for found in findings] == [1, 0.5, 1]


def test_detection_is_skipped_without_a_model(
    store, run, detector, yolo, monkeypatch, capsys
):
    def offline(*_):
        raise ModelError("Can't download the model")

    with monkeypatch.context() as patch:
        patch.setattr(detection, "model_path", offline)
        run_checks(store, run, [detector])
    assert "skipped objects. Can't download the model" in capsys.readouterr().out

    run_checks(store, run, [detector])  # back online
    version = producer_versions([detector])["objects"]
    assert store.list_finished(run.id, version) == {"a", "b"}


def test_usage_statistics_and_installs_are_off(tmp_path):
    """In a new process, because the package reads its settings only once.

    It turns its statistics off by itself under pytest, so that is hidden too.
    """
    script = """
import json, sys
from pathlib import Path
from photopost.detection import _import_yolo
_import_yolo(Path(sys.argv[1]))
from ultralytics import utils
from ultralytics.utils import events
print(json.dumps([utils.ONLINE, utils.AUTOINSTALL, utils.SETTINGS["sync"],
    str(utils.SETTINGS_FILE), utils.TESTS_RUNNING, events.Events().enabled]))
"""
    hidden = ("PYTEST", "YOLO")
    environment = {
        name: value for name, value in os.environ.items() if not name.startswith(hidden)
    }
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        env=environment,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    online, autoinstall, sync, file, testing, enabled = json.loads(result.stdout)
    assert (online, autoinstall, sync, enabled) == (False, False, False, False)
    assert not testing
    assert Path(file).is_relative_to(tmp_path)


@pytest.mark.slow
def test_real_model_finds_people(tmp_path):
    """Downloads the model the first time, and keeps it for later test runs."""
    cache = Path("~/Library/Caches/photopost-tests").expanduser()
    try:
        model_path(cache, detection.MODEL)
    except ModelError as error:
        pytest.skip(str(error))
    detector = ObjectDetector()
    detector.prepare(cache)
    package = Path(importlib.util.find_spec("ultralytics").origin).parent
    photo = CheckInput(
        photo=Photo(content_hash="bus", jpg_path=Path("bus.jpg")),
        preview=package / "assets" / "bus.jpg",  # four people next to a bus
        found={},
    )
    [findings] = detector.run([photo])
    people = [found for found in findings.detections if found.confidence > 0.5]
    assert [found.label for found in people] == [PERSON] * 4
    for found in findings.detections:
        box = found.box
        assert 0 <= box.left <= box.left + box.width <= 1.000001
        assert 0 <= box.top <= box.top + box.height <= 1.000001


@pytest.fixture
def tool():
    spec = importlib.util.spec_from_file_location("draw_detections", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_boxes_are_drawn_on_copies(store, run, detector, tool, monkeypatch, tmp_path):
    monkeypatch.setattr(tool, "CHECKS", (detector,))
    run_checks(store, run, [detector])
    preview = preview_path(store.data_dir, "a")
    before = preview.read_bytes()

    output = tmp_path / "boxes"
    assert tool.draw_game(store, run.game_folder, output) == 2
    assert sorted(path.name for path in output.iterdir()) == [
        "0001_DSC_a.jpg",
        "0002_DSC_b.jpg",
    ]
    with Image.open(output / "0001_DSC_a.jpg") as image:
        red, green, _ = image.getpixel((60, 11))  # the top edge of the person's box
        assert red > green
    assert preview.read_bytes() == before

    with pytest.raises(FileExistsError):
        tool.draw_game(store, run.game_folder, output)


def test_mistyped_game_folder_is_reported(tool, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    missing, output = str(tmp_path / "nope"), str(tmp_path / "boxes")
    monkeypatch.setattr(sys, "argv", ["draw_detections.py", missing, output])
    with pytest.raises(SystemExit, match="There is no folder"):
        tool.main()
    assert list(tmp_path.iterdir()) == []


def test_nothing_to_draw_leaves_no_folder(store, run, tool, tmp_path):
    output = tmp_path / "boxes"
    with pytest.raises(SystemExit, match="Nothing to draw"):
        tool.draw_game(store, run.game_folder, output)
    assert not output.exists()


def test_folder_that_cant_be_created_is_reported(
    store, run, detector, tool, monkeypatch, tmp_path
):
    run_checks(store, run, [detector])
    monkeypatch.setattr(tool, "real_path", lambda folder: run.game_folder)
    settings = SimpleNamespace(data_dir=store.data_dir)
    monkeypatch.setattr(tool, "load_settings", lambda: settings)
    (tmp_path / "file").touch()
    output = str(tmp_path / "file" / "boxes")
    monkeypatch.setattr(sys, "argv", ["draw_detections.py", "game", output])
    with pytest.raises(SystemExit, match="Not a directory"):
        tool.main()
