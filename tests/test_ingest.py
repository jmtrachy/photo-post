import hashlib

import pytest

from photopost import ingest
from photopost.ingest import IngestError, Shot, find_shots, ingest_photos
from photopost.store import Decision, Store


@pytest.fixture
def game(tmp_path):
    folder = tmp_path / "game"
    folder.mkdir()
    return folder


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "data" / "photopost.db") as store:
        yield store


@pytest.fixture
def run(store, game):
    return store.create_run(game, {})


def add(folder, *names):
    """Create throwaway files, each with its own content."""
    for name in names:
        path = folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(f"content of {name}".encode())


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(folder):
    return {
        path: (path.stat().st_mtime_ns, path.is_file() and path.read_bytes())
        for path in folder.rglob("*")
    }


# Finding and pairing


def test_pairs_and_orphans(game):
    add(game, "DSC_1.NEF", "DSC_1.JPG", "DSC_2.JPG", "DSC_3.NEF")
    assert find_shots(game) == [
        Shot(jpg=game / "DSC_1.JPG", nef=game / "DSC_1.NEF"),
        Shot(jpg=game / "DSC_2.JPG"),
        Shot(nef=game / "DSC_3.NEF"),
    ]


def test_capitalization_is_ignored(game):
    add(game, "DSC_1.nef", "dsc_1.Jpg", "DSC_2.jpg")
    assert find_shots(game) == [
        Shot(jpg=game / "dsc_1.Jpg", nef=game / "DSC_1.nef"),
        Shot(jpg=game / "DSC_2.jpg"),
    ]


def test_accents_stored_in_different_ways_still_pair(game):
    add(game, "NEFs/caf\u00e9.NEF", "JPGs/cafe\u0301.JPG")
    assert [shot.kind for shot in find_shots(game)] == ["NEF+JPG"]


def test_only_the_last_extension_is_dropped_from_the_name(game):
    add(game, "DSC_1.NEF", "DSC_1.edited.JPG")
    assert [shot.kind for shot in find_shots(game)] == ["NEF only", "JPG only"]


def test_nefs_and_jpgs_subfolders_are_searched(game):
    add(game, "NEFs/DSC_1.NEF", "JPGs/DSC_1.JPG", "DSC_2.JPG", "NEFs/DSC_2.NEF")
    assert find_shots(game) == [
        Shot(jpg=game / "JPGs" / "DSC_1.JPG", nef=game / "NEFs" / "DSC_1.NEF"),
        Shot(jpg=game / "DSC_2.JPG", nef=game / "NEFs" / "DSC_2.NEF"),
    ]


def test_other_folders_and_files_are_ignored(game):
    add(
        game,
        "DSC_1.JPG",
        "finals/isabel_01.JPG",
        "keepers/isabel_01.JPG",
        "culled/DSC_9.JPG",
        "._DSC_1.JPG",
        "notes.txt",
    )
    (game / "folder.JPG").mkdir()
    assert find_shots(game) == [Shot(jpg=game / "DSC_1.JPG")]


def test_same_name_twice_is_refused(game):
    add(game, "DSC_1.JPG", "JPGs/dsc_1.jpg", "DSC_2.JPG")
    with pytest.raises(IngestError, match=r"DSC_1\.JPG and JPGs/dsc_1\.jpg") as info:
        find_shots(game)
    assert "DSC_2" not in str(info.value)


def test_long_lists_are_shortened(game):
    for number in range(12):
        add(game, f"DSC_{number}.JPG", f"JPGs/DSC_{number}.JPG")
    with pytest.raises(IngestError, match="and 2 more"):
        find_shots(game)


# Registering


def test_photos_are_registered_under_the_hash_of_the_jpg_or_else_the_nef(
    store, run, game
):
    add(game, "DSC_1.NEF", "DSC_1.JPG", "DSC_2.NEF")
    ingest_photos(store, run)

    paired = store.get_photo(sha256(game / "DSC_1.JPG"))
    assert (paired.jpg_path, paired.nef_path) == (
        game / "DSC_1.JPG",
        game / "DSC_1.NEF",
    )
    nef_only = store.get_photo(sha256(game / "DSC_2.NEF"))
    assert (nef_only.jpg_path, nef_only.nef_path) == (None, game / "DSC_2.NEF")
    assert len(store.list_photos(run.id)) == 2


def test_scanning_again_changes_nothing(store, run, game):
    add(game, "DSC_1.NEF", "DSC_1.JPG", "DSC_2.JPG")
    ingest_photos(store, run)
    photos = store.list_photos(run.id)
    ingest_photos(store, run)
    assert store.list_photos(run.id) == photos
    assert len(photos) == 2


def test_new_moved_and_renamed_files_are_picked_up(store, run, game):
    add(game, "DSC_1.JPG", "DSC_2.JPG")
    ingest_photos(store, run)
    decided = sha256(game / "DSC_1.JPG")
    store.add_human_decision(decided, run.id, Decision.KEEP)

    (game / "JPGs").mkdir()
    (game / "DSC_1.JPG").rename(game / "JPGs" / "renamed.JPG")
    add(game, "DSC_3.JPG")
    ingest_photos(store, run)

    assert len(store.list_photos(run.id)) == 3
    assert store.get_photo(decided).jpg_path == game / "JPGs" / "renamed.JPG"
    assert store.get_decision(decided).decision is Decision.KEEP


def test_missing_photo_leaves_the_run_and_returns_with_its_decision(
    store, run, game, tmp_path, capsys
):
    add(game, "DSC_1.JPG", "DSC_2.JPG")
    ingest_photos(store, run)
    photo_hash = sha256(game / "DSC_1.JPG")
    store.add_human_decision(photo_hash, run.id, Decision.CULL)
    capsys.readouterr()

    (game / "DSC_1.JPG").rename(tmp_path / "DSC_1.JPG")
    ingest_photos(store, run)
    assert len(store.list_photos(run.id)) == 1
    assert "No longer in this run: 1 photo." in capsys.readouterr().out

    (tmp_path / "DSC_1.JPG").rename(game / "DSC_1.JPG")
    ingest_photos(store, run)
    assert len(store.list_photos(run.id)) == 2
    assert store.get_decision(photo_hash).decision is Decision.CULL


def test_finding_no_photos_leaves_the_run_alone(store, run, game, tmp_path):
    add(game, "DSC_1.JPG")
    ingest_photos(store, run)
    (game / "DSC_1.JPG").rename(tmp_path / "DSC_1.JPG")

    with pytest.raises(IngestError, match="There are no"):
        ingest_photos(store, run)
    assert len(store.list_photos(run.id)) == 1


def test_missing_folder_is_reported(store, run, game):
    game.rmdir()
    with pytest.raises(IngestError, match="Can't look for photos"):
        ingest_photos(store, run)


def test_empty_files_are_skipped_with_a_warning(store, run, game, capsys):
    add(game, "DSC_1.NEF", "DSC_2.JPG")
    for name in ("DSC_1.JPG", "DSC_2.NEF", "DSC_3.JPG"):
        (game / name).touch()
    ingest_photos(store, run)

    output = capsys.readouterr().out
    for name in ("DSC_1.JPG", "DSC_2.NEF", "DSC_3.JPG"):
        assert f"Warning: {name} is empty" in output
    files = {(p.jpg_path, p.nef_path) for p in store.list_photos(run.id)}
    assert files == {(None, game / "DSC_1.NEF"), (game / "DSC_2.JPG", None)}


def test_unreadable_file_is_skipped_with_a_warning(store, run, game, capsys):
    add(game, "DSC_1.JPG", "DSC_2.JPG")
    (game / "DSC_1.JPG").chmod(0)
    ingest_photos(store, run)
    assert "Warning: DSC_1.JPG can't be read" in capsys.readouterr().out
    assert len(store.list_photos(run.id)) == 1


def test_read_error_while_hashing_is_a_warning(store, run, game, capsys, monkeypatch):
    add(game, "DSC_1.JPG", "DSC_2.JPG", "DSC_3.JPG", "DSC_3.NEF")
    real_hash = ingest._hash_file

    def failing(path):
        if path.name in ("DSC_1.JPG", "DSC_3.JPG"):
            raise OSError("bad disk")
        return real_hash(path)

    monkeypatch.setattr(ingest, "_hash_file", failing)
    ingest_photos(store, run)
    assert "DSC_1.JPG can't be read, so it was skipped: bad disk" in (
        capsys.readouterr().out
    )
    # The NEF of the pair is still good, so the photo stays in the run.
    files = {(p.jpg_path, p.nef_path) for p in store.list_photos(run.id)}
    assert files == {(game / "DSC_2.JPG", None), (None, game / "DSC_3.NEF")}


def test_nothing_readable_is_an_error(store, run, game):
    (game / "DSC_1.JPG").touch()
    with pytest.raises(
        IngestError, match=r"None of the photos can be read(.|\n)*DSC_1"
    ):
        ingest_photos(store, run)


def test_exact_copies_count_once_and_the_one_with_a_nef_wins(store, run, game, capsys):
    add(game, "DSC_2.JPG", "DSC_2.NEF")
    (game / "DSC_1 copy.JPG").write_bytes((game / "DSC_2.JPG").read_bytes())
    ingest_photos(store, run)

    [photo] = store.list_photos(run.id)
    assert photo.jpg_path == game / "DSC_2.JPG"
    assert "DSC_1 copy.JPG is an exact copy of DSC_2.JPG" in capsys.readouterr().out


def test_skipped_copy_names_its_nef_too(store, run, game, capsys):
    add(game, "DSC_1.JPG", "DSC_1.NEF", "DSC_2.NEF")
    (game / "DSC_2.JPG").write_bytes((game / "DSC_1.JPG").read_bytes())
    ingest_photos(store, run)
    assert (
        "DSC_2.JPG is an exact copy of DSC_1.JPG, so it and DSC_2.NEF were skipped"
    ) in capsys.readouterr().out


# Output


def test_jpeg_only_game_has_a_plain_summary(store, run, game, capsys):
    add(game, "DSC_1.JPG", "DSC_2.JPG")
    ingest_photos(store, run)
    assert capsys.readouterr().out.strip() == "2 photos (JPG only)"


def test_mixed_game_counts_each_kind(store, run, game, capsys):
    add(game, "DSC_1.JPG", "DSC_1.NEF", "DSC_2.JPG", "DSC_2.NEF", "DSC_3.JPG")
    ingest_photos(store, run)
    assert capsys.readouterr().out.strip() == "3 photos: 2 NEF+JPG, 1 JPG only"


def test_progress_is_shown(store, run, game, capsys, monkeypatch):
    monkeypatch.setattr(ingest, "PROGRESS_INTERVAL", 2)
    add(game, *(f"DSC_{number}.JPG" for number in range(4)))
    ingest_photos(store, run)
    output = capsys.readouterr().out
    assert "Read 2 of 4 photos" in output
    assert "Read 4 of" not in output


def test_photo_files_are_never_changed(store, run, game):
    add(game, "DSC_1.JPG", "DSC_1.NEF", "NEFs/DSC_2.NEF", "finals/isabel_01.JPG")
    before = snapshot(game)
    ingest_photos(store, run)
    ingest_photos(store, run)
    assert snapshot(game) == before
