from pathlib import Path

import pytest

from photopost.config import Settings
from photopost.setup import SetupError, set_up_run
from photopost.store import Store

GAME = Path("/games/mta_vs_rush")
ANSWERS = {
    "team": "MTA U16 Girls",
    "field": "navy",
    "keeper": "neon green",
    "opponent": "white",
    "Mode": "get it done",
    "Cull": "10",
    "Keep": "90",
}
CONFIG = {
    "game_folder": str(GAME),
    "team_name": "MTA U16 Girls",
    "field_kit_color": "navy",
    "keeper_kit_color": "neon green",
    "opponent_kit_color": "white",
    "mode": "get_it_done",
    "auto_cull_threshold": 10,
    "auto_keep_threshold": 90,
}


class Person:
    """Answers questions by a word in them. Anything else gets Enter."""

    def __init__(self):
        self.answers = {}
        self.asked = []

    def __call__(self, question):
        self.asked.append(question.strip())
        for word, answers in self.answers.items():
            if word in question:
                if isinstance(answers, str):
                    return answers
                return answers.pop(0) if answers else ""
        return ""


@pytest.fixture
def person(monkeypatch):
    person = Person()
    monkeypatch.setattr("builtins.input", person)
    return person


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "photopost.db") as store:
        yield store


def set_up(store, folder=GAME, config=None, settings=None, change=False):
    """Set up the folder's run, and return the config that's saved."""
    run = store.find_run(folder) or store.create_run(folder, config or {})
    set_up_run(store, run, settings=settings or Settings(), change=change)
    return store.get_run(run.id).config


def test_answers_are_saved_with_the_run(store, person):
    person.answers = ANSWERS
    assert set_up(store) == CONFIG
    assert len(person.asked) == 7


def test_first_game_has_nothing_to_suggest_but_the_mode(store, person):
    person.answers = ANSWERS | {"Mode": ""}
    assert set_up(store)["mode"] == "learning"
    assert [question for question in person.asked if "[" in question] == [
        "Mode: learning (review every photo) or get it done? [learning]"
    ]


def test_answered_game_is_shown_and_not_asked(store, person, capsys):
    assert set_up(store, config=CONFIG) == CONFIG
    assert person.asked == []
    output = capsys.readouterr().out
    assert "MTA U16 Girls (field kit: navy, keeper kit: neon green)" in output
    assert "Opponent's kit: white" in output
    assert "get it done (culled without review below 10, kept" in output
    assert "--setup" in output


def test_enter_reuses_the_last_games_answers(store, person):
    store.create_run(Path("/games/last"), CONFIG | {"game_folder": "/games/last"})
    assert set_up(store) == CONFIG
    assert "[neon green]" in person.asked[2]


def test_suggestions_come_from_the_game_answered_last(store, person):
    old = store.create_run(Path("/games/old"), {})
    store.create_run(Path("/games/newer"), CONFIG | {"team_name": "Newer"})
    store.update_run_config(old.id, CONFIG | {"team_name": "Answered last"})
    assert set_up(store)["team_name"] == "Answered last"


def test_changing_answers_starts_from_the_games_own(store, person):
    store.create_run(GAME, CONFIG)
    store.create_run(Path("/games/newer"), CONFIG | {"team_name": "Other"})
    person.answers = {"opponent": "red"}
    assert set_up(store, change=True) == CONFIG | {"opponent_kit_color": "red"}


def test_learning_mode_skips_the_thresholds(store, person):
    store.create_run(Path("/games/last"), CONFIG)
    person.answers = {"Mode": "learning"}
    config = set_up(store, settings=Settings(auto_cull_threshold=5))
    assert (config["auto_cull_threshold"], config["auto_keep_threshold"]) == (0, 100)
    assert len(person.asked) == 5


def test_a_learning_game_doesnt_reset_the_suggested_thresholds(store, person):
    store.create_run(Path("/games/band"), CONFIG)
    learning = {"mode": "learning", "auto_cull_threshold": 0}
    store.create_run(Path("/games/learning"), CONFIG | learning)
    person.answers = {"Mode": "get it done"}
    assert set_up(store) == CONFIG


def test_first_thresholds_come_from_the_settings(store, person):
    person.answers = ANSWERS | {"Cull": "", "Keep": ""}
    config = set_up(
        store, settings=Settings(auto_cull_threshold=5, auto_keep_threshold=95)
    )
    assert (config["auto_cull_threshold"], config["auto_keep_threshold"]) == (5, 95)


@pytest.mark.parametrize(
    ("typed", "mode"),
    [
        ("l", "learning"),
        (" Learning ", "learning"),
        ("get", "get_it_done"),
        ("get_it_done", "get_it_done"),
        ("Get-it-done", "get_it_done"),
    ],
)
def test_mode_can_be_typed_loosely(store, person, typed, mode):
    person.answers = ANSWERS | {"Mode": typed}
    assert set_up(store)["mode"] == mode


@pytest.mark.parametrize(
    ("word", "typed", "message"),
    [
        ("team", ["", "  ", "MTA"], "Please type an answer"),
        ("team", ["\x1b[D", "MTA"], "characters that can't be used"),
        ("Mode", ["fast", "get it done"], 'Please type "learning" or "get it done"'),
        ("Cull", ["ten", "-1", "101", "1.5", "²", "10"], "whole number from 0 to 100"),
    ],
)
def test_invalid_answers_are_asked_again(store, person, capsys, word, typed, message):
    tries = len(typed)
    person.answers = ANSWERS | {word: typed}
    set_up(store)
    assert sum(word in question for question in person.asked) == tries
    assert capsys.readouterr().out.count(message) == tries - 1


def test_thresholds_in_the_wrong_order_are_both_asked_again(store, person, capsys):
    person.answers = ANSWERS | {"Cull": ["90", "10"], "Keep": ["10", "90"]}
    assert set_up(store) == CONFIG
    assert "can't be higher than" in capsys.readouterr().out


def test_game_missing_an_answer_is_asked_with_the_rest_filled_in(store, person):
    """For example, when a later version adds a question."""
    config = {k: v for k, v in CONFIG.items() if k != "opponent_kit_color"}
    person.answers = {"opponent": "white"}
    assert set_up(store, config=config) == CONFIG


def test_unusable_earlier_answers_are_not_suggested(store, person):
    broken = {"team_name": 5, "mode": "gone", "auto_cull_threshold": 10}
    store.create_run(Path("/games/valid"), CONFIG)
    store.create_run(Path("/games/broken"), CONFIG | broken)
    store.create_run(Path("/games/bad_band"), {"mode": "get_it_done"})
    assert set_up(store) == CONFIG


@pytest.mark.parametrize("stop", [EOFError, KeyboardInterrupt])
def test_stopping_partway_saves_nothing(store, monkeypatch, stop):
    answers = iter(["New name", "red"])

    def leave(_):
        try:
            return next(answers)
        except StopIteration:
            raise stop from None

    monkeypatch.setattr("builtins.input", leave)
    store.create_run(GAME, CONFIG)
    with pytest.raises(SetupError if stop is EOFError else KeyboardInterrupt):
        set_up(store, change=True)
    assert store.find_run(GAME).config == CONFIG
