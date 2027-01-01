"""The values that go into and come out of the store."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

# Cull reason for a good frame that lost to a better one in its burst. These culls
# train only the within-burst ranker, not the quality model (requirements §8c).
DUPLICATE = "duplicate"


class Decision(StrEnum):
    KEEP = "keep"
    CULL = "cull"
    CLEARED = "cleared"  # a person undid their decision: the photo is unreviewed


class Source(StrEnum):
    HUMAN = "human"
    AUTO = "auto"


@dataclass(frozen=True, kw_only=True)
class Run:
    id: int
    game_folder: Path
    config: dict[str, Any]
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, kw_only=True)
class Photo:
    """One shot. `captured_at` is the camera's clock, without a time zone."""

    content_hash: str
    jpg_path: Path | None = None
    nef_path: Path | None = None
    captured_at: datetime | None = None


@dataclass(frozen=True, kw_only=True)
class Exif:
    """Camera data. Width and height are as stored, before applying orientation."""

    shutter_seconds: float | None = None
    aperture: float | None = None
    iso: int | None = None
    focal_length_mm: float | None = None
    camera_model: str | None = None
    width: int | None = None
    height: int | None = None
    orientation: int | None = None


@dataclass(frozen=True)
class Box:
    """Fractions of the upright image's width and height, from the top left."""

    left: float
    top: float
    width: float
    height: float


@dataclass(frozen=True, kw_only=True)
class Detection:
    label: str
    confidence: float
    box: Box


@dataclass(frozen=True, kw_only=True)
class Metric:
    name: str
    producer_version: str
    raw_value: float
    score: float
    passed: bool


@dataclass(frozen=True, kw_only=True)
class Flag:
    producer: str
    producer_version: str
    reason: str
    confidence: float


@dataclass(frozen=True, kw_only=True)
class MachineDecision:
    rules_version: str
    decision: Decision
    total_score: float
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class ReviewDecision:
    """A decision made by a person, or by the auto-decide band."""

    photo_hash: str
    run_id: int
    decision: Decision
    source: Source
    cull_reason: str | None
    rules_version: str | None
    created_at: datetime


@dataclass(frozen=True, kw_only=True)
class Correction:
    """A person's score for a metric the machine got wrong."""

    metric_name: str
    score: float
    metric_version: str
    created_at: datetime
