import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from photopost.store import (
    DUPLICATE,
    Box,
    Decision,
    Detection,
    Exif,
    Flag,
    MachineDecision,
    Metric,
    Photo,
    Source,
    Store,
)

GAME = Path("/games/mta_vs_rush")


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "data" / "photopost.db"


@pytest.fixture
def store(db_path):
    with Store(db_path) as store:
        yield store


@pytest.fixture
def run(store):
    return store.create_run(GAME, {"mode": "learning"})


@pytest.fixture
def photo(store, run):
    photo = make_photo("a")
    store.save_photo(run.id, photo)
    return photo.content_hash


@pytest.fixture
def raw(db_path, store):
    """A plain connection, to check what the schema itself allows."""
    connection = sqlite3.connect(db_path, autocommit=True)
    yield connection
    connection.close()


def make_photo(name, **overrides):
    values = {"content_hash": name, "jpg_path": GAME / f"{name}.JPG"}
    return Photo(**(values | overrides))


def make_metric(**overrides):
    values = {
        "name": "sharpness",
        "producer_version": "1",
        "raw_value": 12.5,
        "score": 80.0,
        "passed": True,
    }
    return Metric(**(values | overrides))


# Runs


def test_run_round_trip(store):
    before = datetime.now(UTC)
    run = store.create_run(GAME, {"mode": "learning", "auto_cull_threshold": 0})

    assert store.get_run(run.id) == run
    assert run.game_folder == GAME
    assert run.config == {"mode": "learning", "auto_cull_threshold": 0}
    assert before <= run.created_at == run.updated_at


def test_update_run_config(store, run):
    store.update_run_config(run.id, {"mode": "get_it_done"})

    updated = store.get_run(run.id)
    assert updated.config == {"mode": "get_it_done"}
    assert updated.created_at == run.created_at
    assert updated.updated_at > run.updated_at


def test_unknown_run(store):
    with pytest.raises(KeyError):
        store.get_run(99)
    with pytest.raises(KeyError):
        store.update_run_config(99, {})


def test_find_run_returns_the_latest_for_the_folder(store, run):
    newer = store.create_run(GAME, {})
    store.create_run(Path("/games/other"), {})

    assert store.find_run(GAME) == newer
    assert store.find_run(Path("/games/unknown")) is None


def test_runs_are_listed_with_the_last_changed_first(store, run):
    second = store.create_run(Path("/games/second"), {})
    third = store.create_run(Path("/games/third"), {})
    store.update_run_config(run.id, {"mode": "learning"})
    assert [r.id for r in store.list_runs()] == [run.id, third.id, second.id]


def test_finished_checks_are_listed_per_run_and_version(store, run, photo):
    other = store.create_run(Path("/games/other"), {})
    store.save_photo(other.id, make_photo("b"))
    for photo_hash in (photo, photo, "b"):  # marking twice is fine
        store.mark_finished(photo_hash, "sharpness 1")

    assert store.list_finished(run.id, "sharpness 1") == {photo}
    assert store.list_finished(run.id, "sharpness 2") == set()


def test_data_survives_reopening(db_path):
    with Store(db_path) as store:
        run = store.create_run(GAME, {})
    with Store(db_path) as store:
        assert store.get_run(run.id) == run


# Photos


def test_photo_round_trip_keeps_subseconds(store, run):
    photo = make_photo(
        "a",
        nef_path=GAME / "a.NEF",
        captured_at=datetime(2026, 9, 5, 14, 3, 7, 250000),
    )
    store.save_photo(run.id, photo)
    assert store.get_photo("a") == photo
    assert store.get_photo("missing") is None


def test_photo_with_only_a_nef(store, run):
    photo = Photo(content_hash="n", nef_path=GAME / "n.NEF")
    store.save_photo(run.id, photo)
    assert store.get_photo("n") == photo


def test_photo_needs_a_file(store, run):
    with pytest.raises(sqlite3.IntegrityError):
        store.save_photo(run.id, Photo(content_hash="a"))


def test_capture_time_with_a_zone_is_refused(store, run):
    with pytest.raises(ValueError, match="camera time"):
        store.save_photo(run.id, make_photo("a", captured_at=datetime.now(UTC)))


def test_saving_a_photo_again_updates_its_paths(store, run):
    captured_at = datetime(2026, 9, 5, 14, 3, 7)
    store.save_photo(run.id, make_photo("a", captured_at=captured_at))
    store.save_photo(run.id, make_photo("a", jpg_path=Path("/moved/a.JPG")))

    assert store.list_photos(run.id) == [
        make_photo("a", jpg_path=Path("/moved/a.JPG"), captured_at=captured_at)
    ]


def test_saving_a_photo_without_its_nef_keeps_the_known_path(store, run):
    other = store.create_run(Path("/games/jpg_only_copy"), {})
    store.save_photo(run.id, make_photo("a", nef_path=GAME / "a.NEF"))
    store.save_photo(other.id, make_photo("a"))
    assert store.get_photo("a").nef_path == GAME / "a.NEF"

    store.save_photo(run.id, Photo(content_hash="a", nef_path=Path("/moved/a.NEF")))
    assert store.get_photo("a") == make_photo("a", nef_path=Path("/moved/a.NEF"))


def test_photos_are_listed_per_run_in_shooting_order(store, run):
    other = store.create_run(Path("/games/other"), {})
    noon = datetime(2026, 9, 5, 12)
    store.save_photo(run.id, make_photo("unknown"))
    store.save_photo(run.id, make_photo("x", captured_at=noon.replace(microsecond=5)))
    store.save_photo(run.id, make_photo("y", captured_at=noon))
    store.save_photo(other.id, make_photo("y", captured_at=noon))

    hashes = [photo.content_hash for photo in store.list_photos(run.id)]
    assert hashes == ["y", "x", "unknown"]
    assert [photo.content_hash for photo in store.list_photos(other.id)] == ["y"]


def test_set_run_photos_replaces_the_list_but_keeps_decisions(store, run):
    other = store.create_run(Path("/games/other"), {})
    store.save_photo(other.id, make_photo("a"))
    assert store.set_run_photos(run.id, [make_photo("a"), make_photo("b")]) == 0
    store.replace_bursts(run.id, "1", [["a", "b"]])
    store.add_human_decision("a", run.id, Decision.KEEP)

    assert store.set_run_photos(run.id, [make_photo("b"), make_photo("c")]) == 1

    assert [p.content_hash for p in store.list_photos(run.id)] == ["b", "c"]
    assert store.list_bursts(run.id) == [["b"]]
    assert store.get_decision("a").decision is Decision.KEEP
    assert [p.content_hash for p in store.list_photos(other.id)] == ["a"]


def test_failed_set_run_photos_changes_nothing(store, run, photo):
    with pytest.raises(sqlite3.IntegrityError):
        store.set_run_photos(run.id, [make_photo("b"), Photo(content_hash="no file")])
    assert [p.content_hash for p in store.list_photos(run.id)] == [photo]


def test_photo_in_an_unknown_run_is_not_saved(store):
    with pytest.raises(sqlite3.IntegrityError):
        store.save_photo(99, make_photo("a"))
    assert store.get_photo("a") is None


# Machine values


def test_exif_round_trip_and_replace(store, photo):
    exif = Exif(
        shutter_seconds=1 / 2000,
        aperture=2.8,
        iso=800,
        focal_length_mm=200,
        camera_model="NIKON Z 8",
        width=8256,
        height=5504,
        orientation=1,
    )
    assert store.get_exif(photo) is None
    store.save_exif(photo, exif)
    assert store.get_exif(photo) == exif

    store.save_exif(photo, Exif(iso=400))
    assert store.get_exif(photo) == Exif(iso=400)


def test_bursts_round_trip_and_replace(store, run):
    for name in "abc":
        store.save_photo(run.id, make_photo(name))

    store.replace_bursts(run.id, "1", [["b", "a"], ["c"]])
    assert store.list_bursts(run.id) == [["b", "a"], ["c"]]

    store.replace_bursts(run.id, "2", [["a", "b", "c"]])
    assert store.list_bursts(run.id) == [["a", "b", "c"]]


def test_failed_burst_replacement_keeps_the_old_grouping(store, run, photo):
    store.replace_bursts(run.id, "1", [[photo]])
    with pytest.raises(sqlite3.IntegrityError):
        store.replace_bursts(run.id, "2", [[photo, "not in the run"]])
    assert store.list_bursts(run.id) == [[photo]]


def test_detections_are_replaced_per_version(store, photo):
    person = Detection(label="person", confidence=0.9, box=Box(0.1, 0.2, 0.3, 0.4))
    ball = Detection(label="ball", confidence=0.5, box=Box(0.5, 0.5, 0.01, 0.02))
    store.replace_detections(photo, "1", [person])
    store.replace_detections(photo, "2", [person, ball])
    assert store.list_detections(photo, "1") == [person]
    assert store.list_detections(photo, "2") == [person, ball]

    store.replace_detections(photo, "2", [ball])
    assert store.list_detections(photo, "1") == [person]
    assert store.list_detections(photo, "2") == [ball]


def test_metrics_are_replaced_per_version(store, photo):
    store.save_metric(photo, make_metric())
    store.save_metric(photo, make_metric(score=30, passed=False))
    store.save_metric(photo, make_metric(producer_version="2"))

    assert store.list_metrics(photo) == [
        make_metric(score=30, passed=False),
        make_metric(producer_version="2"),
    ]


@pytest.mark.parametrize("score", [-1, 101])
def test_metric_score_must_be_in_range(store, photo, score):
    with pytest.raises(sqlite3.IntegrityError):
        store.save_metric(photo, make_metric(score=score))


def test_flags_are_replaced_per_check_and_version(store, photo):
    store.replace_flags(photo, "focus", "1", {"focus_elsewhere": 0.9})
    store.replace_flags(photo, "focus", "2", {"focus_elsewhere": 0.8})
    store.replace_flags(photo, "blocked", "1", {"subject_blocked": 0.7})
    store.replace_flags(photo, "focus", "2", {})

    assert store.list_flags(photo) == [
        Flag(
            producer="blocked",
            producer_version="1",
            reason="subject_blocked",
            confidence=0.7,
        ),
        Flag(
            producer="focus",
            producer_version="1",
            reason="focus_elsewhere",
            confidence=0.9,
        ),
    ]


def test_machine_decisions_are_replaced_per_version(store, photo):
    first = MachineDecision(
        rules_version="1",
        decision=Decision.CULL,
        total_score=12,
        reasons=("focus_elsewhere", "subject_blocked"),
    )
    second = MachineDecision(rules_version="2", decision=Decision.CULL, total_score=40)
    revised = MachineDecision(rules_version="2", decision=Decision.KEEP, total_score=70)
    for decision in (first, second, revised):
        store.save_machine_decision(photo, decision)

    assert store.get_machine_decision(photo, "1") == first
    assert store.get_machine_decision(photo, "2") == revised
    assert store.get_machine_decision(photo, "3") is None


def test_machine_cannot_clear_a_decision(store, photo):
    cleared = MachineDecision(
        rules_version="1", decision=Decision.CLEARED, total_score=0
    )
    with pytest.raises(sqlite3.IntegrityError):
        store.save_machine_decision(photo, cleared)


# Decisions


def test_human_decision_round_trip(store, run, photo):
    assert store.get_decision(photo) is None
    store.add_human_decision(
        photo, run.id, Decision.CULL, cull_reason=DUPLICATE, rules_version="1"
    )

    decision = store.get_decision(photo)
    assert decision.photo_hash == photo
    assert decision.run_id == run.id
    assert decision.decision is Decision.CULL
    assert decision.source is Source.HUMAN
    assert decision.cull_reason == "duplicate"
    assert decision.rules_version == "1"
    assert decision.created_at.tzinfo is not None


def test_latest_human_decision_applies_and_history_is_kept(store, run, photo):
    store.add_human_decision(photo, run.id, Decision.CULL)
    store.add_human_decision(photo, run.id, Decision.KEEP)

    assert store.get_decision(photo).decision is Decision.KEEP
    history = [entry.decision for entry in store.list_decision_history(photo)]
    assert history == [Decision.CULL, Decision.KEEP]


def test_cleared_photo_is_unreviewed_until_decided_again(store, run, photo):
    store.save_auto_decision(photo, run.id, Decision.KEEP, rules_version="1")
    store.add_human_decision(photo, run.id, Decision.CULL)
    store.add_human_decision(photo, run.id, Decision.CLEARED)
    assert store.get_decision(photo) is None
    assert store.list_training_decisions() == []

    store.add_human_decision(photo, run.id, Decision.KEEP)
    assert store.get_decision(photo).decision is Decision.KEEP


def test_decision_follows_the_photo_to_another_run(store, run, photo):
    other = store.create_run(Path("/games/copy"), {})
    store.save_photo(other.id, make_photo(photo))
    store.add_human_decision(photo, run.id, Decision.KEEP)
    assert store.get_decision(photo).run_id == run.id


def test_auto_decision_is_replaced_by_a_newer_one(store, run, photo):
    store.save_auto_decision(photo, run.id, Decision.CULL, rules_version="1")
    store.save_auto_decision(photo, run.id, Decision.KEEP, rules_version="2")

    [decision] = store.list_decision_history(photo)
    assert decision == store.get_decision(photo)
    assert decision.source is Source.AUTO
    assert decision.decision is Decision.KEEP
    assert decision.rules_version == "2"


def test_auto_decision_never_overrides_a_human_one(store, run, photo):
    store.add_human_decision(photo, run.id, Decision.KEEP)
    store.save_auto_decision(photo, run.id, Decision.CULL, rules_version="1")
    assert store.get_decision(photo).source is Source.HUMAN
    assert store.get_decision(photo).decision is Decision.KEEP


def test_delete_auto_decisions_keeps_human_ones(store, run, photo):
    other = store.create_run(Path("/games/other"), {})
    for name in ("b", "c"):
        store.save_photo(run.id, make_photo(name))
    store.add_human_decision(photo, run.id, Decision.KEEP)
    store.save_auto_decision("b", run.id, Decision.CULL, rules_version="1")
    store.save_auto_decision("c", other.id, Decision.CULL, rules_version="1")

    store.delete_auto_decisions(run.id)

    assert store.get_decision(photo).decision is Decision.KEEP
    assert store.get_decision("b") is None
    assert store.get_decision("c").source is Source.AUTO


def test_training_decisions_are_human_only_with_duplicates_marked(store, run):
    for name in "abc":
        store.save_photo(run.id, make_photo(name))
    store.add_human_decision("a", run.id, Decision.CULL)
    store.add_human_decision("a", run.id, Decision.KEEP)
    store.add_human_decision("b", run.id, Decision.CULL, cull_reason=DUPLICATE)
    store.save_auto_decision("c", run.id, Decision.CULL, rules_version="1")

    training = store.list_training_decisions()
    assert [(d.photo_hash, d.decision, d.cull_reason) for d in training] == [
        ("a", Decision.KEEP, None),
        ("b", Decision.CULL, DUPLICATE),
    ]


def test_only_culls_have_a_cull_reason(store, run, photo):
    with pytest.raises(sqlite3.IntegrityError):
        store.add_human_decision(photo, run.id, Decision.KEEP, cull_reason=DUPLICATE)


def test_auto_decision_cannot_clear(store, run, photo):
    with pytest.raises(sqlite3.IntegrityError):
        store.save_auto_decision(photo, run.id, Decision.CLEARED, rules_version="1")


def test_reanalysis_leaves_human_values_alone(store, run, photo):
    store.add_human_decision(photo, run.id, Decision.KEEP, rules_version="1")
    store.add_metric_correction(photo, run.id, "sharpness", 90, metric_version="1")
    decision = store.get_decision(photo)
    corrections = store.list_metric_corrections(photo)

    store.save_photo(run.id, make_photo(photo))
    store.save_metric(photo, make_metric(score=5, passed=False))
    store.replace_flags(photo, "focus", "1", {"focus_elsewhere": 1})
    store.save_machine_decision(
        photo,
        MachineDecision(rules_version="1", decision=Decision.CULL, total_score=5),
    )
    store.save_auto_decision(photo, run.id, Decision.CULL, rules_version="1")
    store.delete_auto_decisions(run.id)

    assert store.get_decision(photo) == decision
    assert store.list_metric_corrections(photo) == corrections


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE human_decisions SET decision = 'cull'",
        "UPDATE human_decisions SET source = 'auto'",
        "DELETE FROM human_decisions",
        (
            "INSERT OR REPLACE INTO human_decisions "
            "(id, photo_hash, run_id, decision, source, created_at) "
            "SELECT id, photo_hash, run_id, 'cull', 'auto', created_at "
            "FROM human_decisions"
        ),
        "UPDATE metric_corrections SET score = 1",
        "DELETE FROM metric_corrections",
        (
            "INSERT OR REPLACE INTO metric_corrections "
            "(id, photo_hash, run_id, metric_name, created_at) "
            "SELECT id, photo_hash, run_id, metric_name, created_at "
            "FROM metric_corrections"
        ),
    ],
)
def test_schema_blocks_overwriting_human_values(store, run, photo, raw, sql):
    store.add_human_decision(photo, run.id, Decision.KEEP)
    store.add_metric_correction(photo, run.id, "sharpness", 90, metric_version="1")

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        raw.execute(sql)

    assert store.get_decision(photo).decision is Decision.KEEP
    assert store.list_metric_corrections(photo)[0].score == 90


def test_schema_blocks_turning_an_auto_decision_into_a_human_one(
    store, run, photo, raw
):
    store.save_auto_decision(photo, run.id, Decision.KEEP, rules_version="1")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        raw.execute("UPDATE human_decisions SET source = 'human'")


def test_schema_blocks_an_auto_decision_from_replacing_a_human_one(
    store, run, photo, raw
):
    store.add_human_decision(photo, run.id, Decision.KEEP)
    store.save_photo(run.id, make_photo("b"))
    store.save_auto_decision("b", run.id, Decision.CULL, rules_version="1")

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        raw.execute(
            "UPDATE OR REPLACE human_decisions SET id = "
            "(SELECT id FROM human_decisions WHERE source = 'human') "
            "WHERE source = 'auto'"
        )
    assert store.get_decision(photo).decision is Decision.KEEP


# Metric corrections


def test_latest_correction_per_metric_applies(store, run, photo):
    store.add_metric_correction(photo, run.id, "sharpness", 30, metric_version="1")
    store.add_metric_correction(photo, run.id, "sharpness", 40, metric_version="2")
    store.add_metric_correction(photo, run.id, "exposure", 60, metric_version="1")

    corrections = store.list_metric_corrections(photo)
    assert [(c.metric_name, c.score, c.metric_version) for c in corrections] == [
        ("exposure", 60, "1"),
        ("sharpness", 40, "2"),
    ]


def test_cleared_correction_no_longer_applies(store, run, photo):
    store.add_metric_correction(photo, run.id, "sharpness", 30, metric_version="1")
    store.clear_metric_correction(photo, run.id, "sharpness")
    assert store.list_metric_corrections(photo) == []


# Player tags


def test_player_tags_can_be_added_and_removed(store, photo):
    for name in ("Lauren", "Isabel", "Isabel"):
        store.add_player_tag(photo, name)
    assert store.list_player_tags(photo) == ["Isabel", "Lauren"]

    store.remove_player_tag(photo, "Lauren")
    assert store.list_player_tags(photo) == ["Isabel"]


# Transactions


def test_failed_transaction_saves_nothing(store, run):
    with pytest.raises(RuntimeError), store.transaction():
        store.save_photo(run.id, make_photo("a"))
        raise RuntimeError
    assert store.list_photos(run.id) == []


def test_failed_inner_transaction_keeps_the_outer_one(store, run, photo):
    with store.transaction():
        store.add_player_tag(photo, "Isabel")
        with pytest.raises(sqlite3.IntegrityError):
            store.save_photo(99, make_photo("b"))
    assert store.list_player_tags(photo) == ["Isabel"]
    assert store.get_photo("b") is None
