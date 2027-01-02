"""Flag photos that look too dark, too bright or blown out.

This only ever asks for a look. A photo that's too dark as a JPG may be fine once
its NEF is edited, so exposure alone never rejects one (requirements §1b).
"""

from collections.abc import Sequence
from pathlib import Path
from types import MappingProxyType

from PIL import Image

from photopost.analysis import Check, CheckInput, Findings, Measurement

PASS_LINE = 50

# Average brightness, from 0 (black) to 1 (white). The score is 100 between the
# two good values, and falls evenly to 0 at the darkest and the brightest. The
# range is wide because night games have a dark background.
DARKEST = 0.05
GOOD_FROM = 0.30
GOOD_TO = 0.65
BRIGHTEST = 0.95

WHITE = 250  # of 255: from here up there's no detail left
MOST_CLIPPED = 0.20  # the share of white pixels that scores 0


class Exposure(Check):
    name = "exposure"
    version = "1"
    pass_lines = MappingProxyType(
        {"exposure": PASS_LINE, "clipped_highlights": PASS_LINE}
    )
    review_reasons = frozenset({"underexposed", "overexposed", "clipped_highlights"})

    def run(self, photos: Sequence[CheckInput]) -> list[Findings]:
        return [_measure(photo.preview) for photo in photos]


def _measure(preview: Path) -> Findings:
    with Image.open(preview) as image:
        histogram = image.convert("L").histogram()
    pixels = sum(histogram)
    brightness = (
        sum(level * count for level, count in enumerate(histogram)) / pixels / 255
    )
    clipped = sum(histogram[WHITE:]) / pixels

    darkness_score = _score(brightness, worst=DARKEST, best=GOOD_FROM)
    lightness_score = _score(brightness, worst=BRIGHTEST, best=GOOD_TO)
    clipped_score = _score(clipped, worst=MOST_CLIPPED, best=0)
    scores = {
        "underexposed": darkness_score,
        "overexposed": lightness_score,
        "clipped_highlights": clipped_score,
    }
    return Findings(
        metrics={
            "exposure": Measurement(
                raw_value=brightness, score=min(darkness_score, lightness_score)
            ),
            "clipped_highlights": Measurement(raw_value=clipped, score=clipped_score),
        },
        # The further below the pass line, the more certain.
        flags={
            reason: 1 - score / 100
            for reason, score in scores.items()
            if score < PASS_LINE
        },
    )


def _score(value: float, *, worst: float, best: float) -> float:
    """Return 0 at the worst value, 100 at the best, and in proportion between."""
    return 100 * min(max((value - worst) / (best - worst), 0), 1)
