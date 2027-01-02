from datetime import datetime, timedelta
from pathlib import Path

import pytest

from photopost import cli
from photopost.bursts import group_bursts, in_bursts
from photopost.config import Settings
from photopost.store import Photo, Store

START = datetime(2026, 12, 19, 20, 26, 3, 420000)
# The sample burst: DSC_1210 to 1216, then 1217 to 1219 after a 0.64 s gap.
SAMPLE = [0, 0.04, 0.09, 0.14, 0.19, 0.24, 0.29, 0.93, 0.97, 1.02]


def make_photos(times):
    """Return one photo per time in seconds, named by its place in the list."""
    return [
        Photo(
            content_hash=str(number),
            jpg_path=Path(f"/game/{number}.JPG"),
            captured_at=None if time is None else START + timedelta(seconds=time),
        )
        for number, time in enumerate(times)
    ]


def sizes(times, gap=0.75):
    return [len(burst) for burst in in_bursts(make_photos(times), gap)]


@pytest.mark.parametrize(
    ("times", "expected"),
    [
        ([], []),
        ([0], [1]),
        ([0, 0.05, 3, 3.05, 9], [2, 2, 1]),
        ([0, 0.75], [2]),  # exactly the gap is still one burst
        ([0, 0.76], [1, 1]),
        ([0, 0], [2]),
        # The gap is between neighbors, so a long burst isn't cut off.
        ([0, 0.7, 1.4, 2.1], [4]),
        ([0, 0.05, None, None], [2, 1, 1]),
    ],
)
def test_photos_are_grouped_by_the_time_between_them(times, expected):
    assert sizes(times) == expected


def test_gap_decides_whether_a_pause_splits_a_play():
    assert sizes(SAMPLE, 0.5) == [7, 3]
    assert sizes(SAMPLE, 0.75) == [10]


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "data" / "photopost.db") as store:
        yield store


def test_bursts_are_stored_in_shooting_order_and_regrouped(store, capsys):
    run = store.create_run(Path("/game"), {})
    for photo in reversed(make_photos(SAMPLE)):
        store.save_photo(run.id, photo)

    group_bursts(store, run, gap_seconds=0.5)
    assert store.list_bursts(run.id) == [list("0123456"), list("789")]
    assert "2 bursts" in capsys.readouterr().out

    group_bursts(store, run, gap_seconds=0.75)
    assert store.list_bursts(run.id) == [list("0123456789")]
    assert "1 burst\n" in capsys.readouterr().out


@pytest.mark.parametrize(("gap", "bursts"), [(0.5, 2), (0.75, 1)])
def test_command_uses_the_gap_setting(store, gap, bursts):
    run = store.create_run(Path("/game"), {})
    for photo in make_photos(SAMPLE):
        store.save_photo(run.id, photo)

    steps = dict(cli.steps(Settings(burst_gap_seconds=gap)))
    steps["Group bursts"](store, run)
    assert len(store.list_bursts(run.id)) == bursts
