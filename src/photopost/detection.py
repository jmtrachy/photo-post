"""Find the people and the ball in each photo.

Uses YOLO26 from the `ultralytics` package. Everything runs on this Mac.
"""

import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from PIL import Image

from photopost.analysis import Check, CheckInput, Findings
from photopost.models import Model, model_path
from photopost.store import Box, Detection

PERSON = "person"
BALL = "ball"
LABELS = {0: PERSON, 32: BALL}  # by their number in the COCO classes YOLO knows

# The sizes m, l and x found nearly the same people and balls in 94 sample photos.
# See docs/spikes/detection-model.md.
MODEL = Model(
    name="yolo26l.pt",
    url="https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26l.pt",
    sha256="9fe3c544f2b19bebad7ea41e76d7ad3d88b7c2f10d11d24430c5311f6b32db26",
    megabytes=53,
)
IMAGE_SIZE = 1280  # pixels on the long edge, so that a far away ball isn't lost

# Kept low on purpose: a check that uses the boxes picks its own, higher limit.
# Boxes under about 0.25 are often wrong.
MIN_CONFIDENCE = 0.05


class ObjectDetector(Check):
    """Stores a box for every person and ball."""

    name = "objects"
    version = f"1 {MODEL.name} {IMAGE_SIZE}"

    def __init__(self) -> None:
        self._model: Any = None
        self._device = ""

    def prepare(self, data_dir: Path) -> None:
        if self._model is None:
            path = model_path(data_dir, MODEL)
            yolo = _import_yolo(data_dir)
            self._device = best_device()
            self._model = yolo(path)

    def run(self, photos: Sequence[CheckInput]) -> list[Findings]:
        images = [_load(photo.preview) for photo in photos]
        # YOLO pads a batch of mixed shapes, which slightly changes what it finds. So
        # that a photo's boxes don't depend on its neighbors, keep each shape apart.
        by_size: dict[tuple[int, int], list[int]] = {}
        for position, image in enumerate(images):
            by_size.setdefault(image.size, []).append(position)
        findings = [Findings()] * len(images)
        for positions in by_size.values():
            results = self._model.predict(
                [images[position] for position in positions],
                imgsz=IMAGE_SIZE,
                conf=MIN_CONFIDENCE,
                classes=list(LABELS),
                device=self._device,
                verbose=False,
            )
            for position, result in zip(positions, results, strict=True):
                findings[position] = Findings(detections=_detections(result.boxes))
        return findings


def best_device() -> str:
    """Return the Apple Silicon GPU if PyTorch can use it, or else the CPU."""
    import torch

    return "mps" if torch.backends.mps.is_available() else "cpu"


def _import_yolo(data_dir: Path) -> Any:
    """Import YOLO with its usage statistics, downloads and installs turned off.

    It reads these settings while it's imported. The import also takes a few
    seconds, so it waits until there are photos to check.
    """
    os.environ["YOLO_OFFLINE"] = "true"
    os.environ["YOLO_AUTOINSTALL"] = "false"
    os.environ["YOLO_VERBOSE"] = "false"
    os.environ["YOLO_CONFIG_DIR"] = str(data_dir / "models")
    from ultralytics import YOLO, settings

    if settings["sync"]:
        settings.update(sync=False)
    return YOLO


def _load(preview: Path) -> Image.Image:
    with Image.open(preview) as image:
        return image.convert("RGB")


def _detections(boxes: Any) -> list[Detection]:
    return [
        Detection(
            label=LABELS[int(label)],
            confidence=confidence,
            box=Box(left, top, right - left, bottom - top),
        )
        for label, confidence, (left, top, right, bottom) in zip(
            boxes.cls.tolist(), boxes.conf.tolist(), boxes.xyxyn.tolist(), strict=True
        )
    ]
