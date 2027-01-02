"""Group a run's photos into bursts by the time between them.

The camera's own burst numbers aren't used: many photos have none, and in two whole
games the time between photos never split one of the camera's bursts.
"""

from collections.abc import Iterable
from datetime import timedelta

from photopost.store import Photo, Run, Store
from photopost.terminal import say

VERSION = "1"  # raise this when the grouping rule changes


def group_bursts(store: Store, run: Run, *, gap_seconds: float) -> None:
    """Group the run's photos again. It's quick, and the gap may have changed."""
    bursts = in_bursts(store.list_photos(run.id), gap_seconds)
    store.replace_bursts(
        run.id,
        f"capture-time {VERSION} ({gap_seconds:g} s)",
        [[photo.content_hash for photo in burst] for burst in bursts],
    )
    say(f"{len(bursts):,} burst{'' if len(bursts) == 1 else 's'}")


def in_bursts(photos: Iterable[Photo], gap_seconds: float) -> list[list[Photo]]:
    """Group photos that are already in shooting order.

    A photo joins the previous one's burst if it was taken within the gap. One
    without a capture time gets a burst of its own.
    """
    gap = timedelta(seconds=gap_seconds)
    bursts: list[list[Photo]] = []
    previous = None
    for photo in photos:
        taken = photo.captured_at
        if previous is not None and taken is not None and taken - previous <= gap:
            bursts[-1].append(photo)
        else:
            bursts.append([photo])
        previous = taken
    return bursts
