"""The list of checks the app runs, and the step that runs them."""

from photopost.analysis import Check, run_checks
from photopost.detection import ObjectDetector
from photopost.exposure import Exposure
from photopost.store import Run, Store

CHECKS: tuple[Check, ...] = (Exposure(), ObjectDetector())


def analyze_photos(store: Store, run: Run) -> None:
    """Run every check on the photos it hasn't finished yet."""
    run_checks(store, run, CHECKS)
