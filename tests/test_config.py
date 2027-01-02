import json
from pathlib import Path

import pytest

from photopost.config import ConfigError, Mode, RunConfig, Settings, load_settings


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Point ~ at a temporary folder so the real config is never read."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return home


@pytest.fixture
def config_file(tmp_path):
    return tmp_path / "config.toml"


def make_run(**overrides):
    options = {
        "game_folder": Path("/games/mta_vs_rush"),
        "team_name": "MTA U16 Girls",
        "field_kit_color": "navy",
        "keeper_kit_color": "yellow",
        "opponent_kit_color": "white",
        "mode": Mode.GET_IT_DONE,
    }
    return RunConfig(**(options | overrides))


# Settings


def test_defaults_when_no_file_exists(home):
    settings = load_settings()

    assert settings.auto_cull_threshold == 0
    assert settings.auto_keep_threshold == 100
    assert settings.team_shot_cutoff == 4
    assert settings.burst_gap_seconds == 0.75
    assert settings.data_dir == home / "photopost" / "data"
    assert list(home.iterdir()) == []


def test_empty_file_gives_defaults(config_file):
    config_file.write_text("")
    assert load_settings(config_file) == Settings()


def test_default_location_is_read(home):
    (home / "photopost").mkdir()
    (home / "photopost" / "config.toml").write_text("team_shot_cutoff = 6")
    assert load_settings().team_shot_cutoff == 6


def test_file_overrides_every_setting(config_file, home):
    config_file.write_text(
        "auto_cull_threshold = 10\n"
        "auto_keep_threshold = 90\n"
        "team_shot_cutoff = 5\n"
        "burst_gap_seconds = 1\n"
        'data_dir = "~/photo data"\n'
    )
    assert load_settings(config_file) == Settings(
        auto_cull_threshold=10,
        auto_keep_threshold=90,
        team_shot_cutoff=5,
        burst_gap_seconds=1,
        data_dir=home / "photo data",
    )


def test_partial_file_keeps_other_defaults(config_file):
    config_file.write_text("auto_cull_threshold = 10")
    assert load_settings(config_file) == Settings(auto_cull_threshold=10)


@pytest.mark.parametrize(
    ("toml", "message"),
    [
        ("auto_cull_threshold = -1", "auto_cull_threshold must be from 0 to 100"),
        ("auto_keep_threshold = 101", "auto_keep_threshold must be from 0 to 100"),
        ("auto_cull_threshold = 10.5", "auto_cull_threshold must be a whole number"),
        ("auto_cull_threshold = true", "auto_cull_threshold must be a whole number"),
        ('auto_keep_threshold = "90"', "auto_keep_threshold must be a whole number"),
        (
            "auto_cull_threshold = 60\nauto_keep_threshold = 40",
            "can't be higher than",
        ),
        ("team_shot_cutoff = 1", "team_shot_cutoff must be at least 2"),
        ('team_shot_cutoff = "4"', "team_shot_cutoff must be a whole number"),
        ("burst_gap_seconds = 0", "burst_gap_seconds must be more than 0"),
        ("burst_gap_seconds = nan", "burst_gap_seconds must be more than 0"),
        ("burst_gap_seconds = 61", "at most 60"),
        ("burst_gap_seconds = true", "burst_gap_seconds must be a number"),
        ('burst_gap_seconds = "1"', "burst_gap_seconds must be a number"),
        ('data_dir = ""', "data_dir must be a path"),
        ("data_dir = 5", "data_dir must be a path"),
        ('data_dir = "relative/data"', "data_dir must be an absolute path"),
        ('data_dir = "~no_such_user_here/data"', "data_dir"),
        ("auto_cul_threshold = 10", "unknown option: auto_cul_threshold"),
        ("auto_cull_threshold =", "Can't read settings"),
    ],
)
def test_invalid_settings_are_rejected(config_file, toml, message):
    config_file.write_text(toml)
    with pytest.raises(ConfigError, match=message) as error:
        load_settings(config_file)
    assert str(config_file) in str(error.value)


def test_unreadable_settings_are_rejected(tmp_path, config_file):
    with pytest.raises(ConfigError, match="Can't read settings"):
        load_settings(tmp_path)
    config_file.write_bytes(b"\xff\xfe")
    with pytest.raises(ConfigError, match="Can't read settings"):
        load_settings(config_file)


# RunConfig


def test_run_config_band_defaults_to_reviewing_everything():
    run = make_run()
    assert (run.auto_cull_threshold, run.auto_keep_threshold) == (0, 100)


def test_get_it_done_keeps_its_band():
    run = make_run(auto_cull_threshold=10, auto_keep_threshold=90)
    assert (run.auto_cull_threshold, run.auto_keep_threshold) == (10, 90)


def test_learning_mode_forces_full_band():
    run = make_run(mode="learning", auto_cull_threshold=10, auto_keep_threshold=90)
    assert run.mode is Mode.LEARNING
    assert (run.auto_cull_threshold, run.auto_keep_threshold) == (0, 100)


def test_run_config_normalizes_input(home, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert make_run(game_folder="~/game").game_folder == home / "game"
    assert make_run(game_folder="game").game_folder == Path.cwd() / "game"
    assert make_run(team_name="  MTA ").team_name == "MTA"


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"game_folder": ""}, "game_folder must be a path"),
        ({"game_folder": None}, "game_folder must be a path"),
        ({"team_name": "  "}, "team_name must be text"),
        ({"field_kit_color": ""}, "field_kit_color must be text"),
        ({"keeper_kit_color": None}, "keeper_kit_color must be text"),
        ({"opponent_kit_color": ""}, "opponent_kit_color must be text"),
        ({"mode": "fast"}, "mode must be one of: learning, get_it_done"),
        ({"auto_cull_threshold": -1}, "auto_cull_threshold must be from"),
        ({"auto_keep_threshold": 101}, "auto_keep_threshold must be from"),
        ({"auto_cull_threshold": 60, "auto_keep_threshold": 40}, "can't be higher"),
    ],
)
def test_invalid_run_config_is_rejected(overrides, message):
    with pytest.raises(ConfigError, match=message):
        make_run(**overrides)


def test_run_config_survives_a_json_round_trip():
    run = make_run(auto_cull_threshold=10, auto_keep_threshold=90)
    assert RunConfig.from_dict(json.loads(json.dumps(run.to_dict()))) == run


def test_from_dict_rejects_missing_and_unknown_options():
    data = make_run().to_dict()
    with pytest.raises(ConfigError, match="unknown option: color"):
        RunConfig.from_dict(data | {"color": "red"})
    del data["team_name"]
    with pytest.raises(ConfigError, match="team_name"):
        RunConfig.from_dict(data)
