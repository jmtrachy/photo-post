import sqlite3
from importlib.metadata import entry_points, version

import pytest

from photopost import cli
from photopost.config import Settings
from photopost.store import Store


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Point ~ at a temporary folder so the real data is never touched."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return home


@pytest.fixture
def game(tmp_path):
    folder = tmp_path / "Game One"
    folder.mkdir()
    (folder / "DSC_0001.JPG").write_bytes(b"photo")
    return folder


@pytest.fixture(autouse=True)
def questions(monkeypatch):
    """Answer every setup question, and return the ones that were asked."""
    asked = []

    def answer(question):
        asked.append(question.strip())
        return "learning" if "Mode" in question else "navy"

    monkeypatch.setattr("builtins.input", answer)
    return asked


@pytest.fixture(autouse=True)
def reviewed(monkeypatch):
    """Replace the review page, which waits for Ctrl-C. Return the runs it got."""
    runs = []
    monkeypatch.setattr(cli, "review_photos", lambda store, run: runs.append(run.id))
    return runs


def saved_runs(home):
    connection = sqlite3.connect(home / "photopost" / "data" / "photopost.db")
    rows = connection.execute("SELECT id, game_folder FROM runs ORDER BY id").fetchall()
    connection.close()
    return rows


def test_version(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out == f"photopost {version('photopost')}\n"


def test_command_is_installed():
    [command] = entry_points(group="console_scripts", name="photopost")
    assert command.load() is cli.main


def test_a_command_is_required(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main([])
    assert exit_info.value.code == 2
    assert "usage: photopost" in capsys.readouterr().err


def test_first_run_is_created_and_logs_each_step(home, game, reviewed, capsys):
    assert cli.main(["run", str(game)]) == 0
    assert reviewed == [1]

    assert saved_runs(home) == [(1, str(game.resolve()))]
    output = capsys.readouterr().out
    assert f"Started {game.resolve()}" in output
    for line in (
        "[1/7] Setup questions",
        "[2/7] Ingest photos",
        "1 photo (JPG only)",
        "[3/7] Read camera data",
        "[4/7] Group bursts",
        "1 burst\n",
        "[5/7] Build previews",
        "[6/7] Analyze photos",
        "[7/7] Review",
    ):
        assert line in output


def test_second_run_continues_the_first(home, game, questions, capsys):
    cli.main(["run", str(game)])
    assert questions
    questions.clear()
    capsys.readouterr()
    assert cli.main(["run", str(game)]) == 0
    assert questions == []

    assert len(saved_runs(home)) == 1
    output = capsys.readouterr().out
    assert f"Continuing {game.resolve()}" in output
    assert "Opponent's kit: navy" in output
    assert "[7/7] Review" in output


def test_setup_option_asks_again(home, game, questions):
    cli.main(["run", str(game)])
    first_time = len(questions)
    assert cli.main(["run", str(game), "--setup"]) == 0
    assert len(questions) == 2 * first_time
    assert len(saved_runs(home)) == 1


def test_unanswered_questions_are_reported(home, game, monkeypatch, capsys):
    def no_terminal(_):
        raise EOFError

    monkeypatch.setattr("builtins.input", no_terminal)
    assert cli.main(["run", str(game)]) == 1
    output = capsys.readouterr()
    assert "no answers were saved" in output.err
    assert "Ingest photos" not in output.out


def test_latest_run_is_used_if_a_folder_already_has_several(home, game):
    """Earlier versions could create more than one."""
    with Store(home / "photopost" / "data" / "photopost.db") as store:
        store.create_run(game.resolve(), {})
        latest = store.create_run(game.resolve(), {})
    cli.main(["run", str(game)])

    assert len(saved_runs(home)) == 2
    with Store(home / "photopost" / "data" / "photopost.db") as store:
        assert len(store.list_photos(latest.id)) == 1


def test_same_folder_typed_differently_is_the_same_run(
    home, game, tmp_path, monkeypatch
):
    link = tmp_path / "link"
    link.symlink_to(game)
    monkeypatch.chdir(tmp_path)
    typed = [str(game), "Game One/", "./Game One", str(link)]
    other_case = tmp_path / "GAME ONE"
    if other_case.exists():  # not on a case-sensitive volume
        typed.append(str(other_case))

    for folder in typed:
        assert cli.main(["run", folder]) == 0
    assert len(saved_runs(home)) == 1


def test_different_folders_get_their_own_runs(home, game, tmp_path):
    other = tmp_path / "Game Two"
    other.mkdir()
    (other / "DSC_0001.JPG").write_bytes(b"other photo")
    cli.main(["run", str(game)])
    cli.main(["run", str(other)])
    assert len(saved_runs(home)) == 2


def test_missing_folder(home, tmp_path, capsys):
    assert cli.main(["run", str(tmp_path / "nope")]) == 1
    assert "There is no folder" in capsys.readouterr().err
    assert list(home.iterdir()) == []


@pytest.mark.parametrize("folder", ["", " "])
def test_empty_folder_is_not_the_current_one(home, folder, capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["run", folder])
    assert exit_info.value.code == 2
    assert "can't be empty" in capsys.readouterr().err
    assert list(home.iterdir()) == []


def test_folder_without_photos_is_reported(home, tmp_path, capsys):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert cli.main(["run", str(empty)]) == 1
    assert "There are no .NEF or .JPG files" in capsys.readouterr().err


def test_file_instead_of_a_folder(tmp_path, capsys):
    file = tmp_path / "photo.JPG"
    file.touch()
    assert cli.main(["run", str(file)]) == 1
    assert "is a file, not a folder" in capsys.readouterr().err


def test_missing_exiftool_is_reported_before_anything_starts(
    home, game, monkeypatch, capsys
):
    monkeypatch.setenv("PATH", "")
    assert cli.main(["run", str(game)]) == 1
    assert "brew install exiftool" in capsys.readouterr().err
    assert list(home.iterdir()) == []


def test_invalid_settings_are_reported(home, game, capsys):
    (home / "photopost").mkdir()
    (home / "photopost" / "config.toml").write_text("nonsense = 1")
    assert cli.main(["run", str(game)]) == 1
    assert "unknown option: nonsense" in capsys.readouterr().err


def test_unreadable_database_is_reported(home, game, capsys):
    data = home / "photopost" / "data"
    data.mkdir(parents=True)
    (data / "photopost.db").write_text("not a database, just some text " * 100)
    assert cli.main(["run", str(game)]) == 1
    assert "Can't open the database" in capsys.readouterr().err


def test_locked_database_is_reported(home, game, monkeypatch, capsys):
    def locked(*_):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(Store, "create_run", locked)
    assert cli.main(["run", str(game)]) == 1
    assert "database is locked" in capsys.readouterr().err


def test_database_is_kept_in_the_data_dir_setting(tmp_path, game):
    data_dir = tmp_path / "elsewhere"
    settings = Settings(data_dir=data_dir)
    cli.run_folder(game, settings, cli.steps(settings))
    assert (data_dir / "photopost.db").is_file()


def test_steps_run_in_order_and_see_config_changes(tmp_path, game):
    seen = []

    def setup(store: Store, run):
        store.update_run_config(run.id, {"team_name": "MTA"})

    def ingest(store: Store, run):
        seen.append(run.config)

    steps = [("Setup", setup), ("Ingest", ingest)]
    cli.run_folder(game, Settings(data_dir=tmp_path / "data"), steps)
    assert seen == [{"team_name": "MTA"}]


def test_interrupted_run_can_be_resumed(home, game, monkeypatch, capsys):
    def interrupt(store, run):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(cli, "ingest_photos", interrupt)
        assert cli.main(["run", str(game)]) == 130
    assert "Run the same command again" in capsys.readouterr().err

    cli.main(["run", str(game)])
    assert len(saved_runs(home)) == 1


def test_game_folder_is_left_untouched(game):
    photo = game / "DSC_0001.JPG"
    before = photo.stat()
    cli.main(["run", str(game)])

    assert list(game.iterdir()) == [photo]
    assert photo.read_bytes() == b"photo"
    assert photo.stat().st_mtime_ns == before.st_mtime_ns
