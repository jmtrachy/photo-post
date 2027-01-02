"""Ask about the game at the start of a run."""

from collections.abc import Callable, Iterable
from typing import Any

from photopost.config import (
    MAX_SCORE,
    MIN_SCORE,
    ConfigError,
    Mode,
    RunConfig,
    Settings,
)
from photopost.store import Run, Store
from photopost.terminal import say

MODE_NAMES = {Mode.LEARNING: "learning", Mode.GET_IT_DONE: "get it done"}


class SetupError(Exception):
    """The questions can't be answered. The message is shown to the user."""


class _InvalidAnswer(ValueError):
    """Shown to the user before the question is asked again."""


def set_up_run(
    store: Store, run: Run, *, settings: Settings, change: bool = False
) -> None:
    """Ask the setup questions, unless the run already has its answers.

    `change` asks them anyway. Nothing is saved until every question is answered.
    """
    config = _saved_answers(run)
    if config is not None and not change:
        _show(config)
        return

    # This game's own answers come first, then the game answered most recently.
    others = (other.config for other in store.list_runs() if other.id != run.id)
    previous = [run.config, *others]
    say("Press Enter to accept the answer in [brackets].")
    try:
        config = _ask_all(run, previous, settings)
    except EOFError:
        print()  # the cursor is still on the question's line
        raise SetupError(
            "The setup questions weren't all answered, so no answers were saved. "
            "Run the same command again in a terminal to answer them."
        ) from None
    store.update_run_config(run.id, config.to_dict())


def _saved_answers(run: Run) -> RunConfig | None:
    try:
        return RunConfig.from_dict(run.config)
    except ConfigError:  # not asked yet, or a question was added since
        return None


def _show(config: RunConfig) -> None:
    say(
        f"Team: {config.team_name} "
        f"(field kit: {config.field_kit_color}, keeper kit: {config.keeper_kit_color})"
    )
    say(f"Opponent's kit: {config.opponent_kit_color}")
    if config.mode is Mode.LEARNING:
        band = "every photo is reviewed"
    else:
        band = (
            f"culled without review below {config.auto_cull_threshold}, "
            f"kept without review above {config.auto_keep_threshold}"
        )
    say(f"Mode: {MODE_NAMES[config.mode]} ({band})")
    say("To change these answers, add --setup to the command.")


def _ask_all(run: Run, previous: list[dict[str, Any]], settings: Settings) -> RunConfig:
    def ask_text(question: str, name: str) -> str:
        return _ask(question, _text, _previous(previous, name, _text))

    answers: dict[str, Any] = {
        "game_folder": run.game_folder,
        "team_name": ask_text("Which team do you care about?", "team_name"),
        "field_kit_color": ask_text(
            "Their field players' kit color?", "field_kit_color"
        ),
        "keeper_kit_color": ask_text("Their keeper's kit color?", "keeper_kit_color"),
        "opponent_kit_color": ask_text(
            "The opponent's kit color?", "opponent_kit_color"
        ),
    }
    mode = _ask(
        "Mode: learning (review every photo) or get it done?",
        _mode,
        MODE_NAMES[Mode(_previous(previous, "mode", Mode) or Mode.LEARNING)],
    )
    band = (MIN_SCORE, MAX_SCORE)
    if mode is Mode.GET_IT_DONE:
        band = _ask_band(*_previous_band(previous, settings))
    return RunConfig(
        **answers, mode=mode, auto_cull_threshold=band[0], auto_keep_threshold=band[1]
    )


def _ask_band(auto_cull: int, auto_keep: int) -> tuple[int, int]:
    while True:
        cull = _ask("Cull without review below which score?", _score, str(auto_cull))
        keep = _ask("Keep without review above which score?", _score, str(auto_keep))
        if cull <= keep:
            return cull, keep
        say(f"The cull score ({cull}) can't be higher than the keep score ({keep}).")


def _ask[T](question: str, parse: Callable[[str], T], default: str | None) -> T:
    """Ask until there's a valid answer. Enter accepts the default."""
    hint = "" if default is None else f" [{default}]"
    while True:
        answer = input(f"      {question}{hint} ").strip()
        try:
            return parse(answer or default or "")
        except _InvalidAnswer as error:
            say(str(error))


def _text(answer: Any) -> str:
    if not isinstance(answer, str) or not answer.strip():
        raise _InvalidAnswer("Please type an answer.")
    if not answer.isprintable():  # an arrow key types invisible characters
        raise _InvalidAnswer("That has characters that can't be used. Try again.")
    return answer.strip()


def _mode(answer: str) -> Mode:
    typed = " ".join(answer.lower().replace("_", " ").replace("-", " ").split())
    for mode, name in MODE_NAMES.items():
        if typed and name.startswith(typed):  # "l" and "get" are enough
            return mode
    raise _InvalidAnswer('Please type "learning" or "get it done".')


def _score(answer: str) -> int:
    # isdecimal alone also accepts digits from other alphabets.
    if answer.isascii() and answer.isdecimal() and len(answer) <= len(str(MAX_SCORE)):
        score = int(answer)
        if MIN_SCORE <= score <= MAX_SCORE:
            return score
    raise _InvalidAnswer(f"Please type a whole number from {MIN_SCORE} to {MAX_SCORE}.")


def _previous(
    configs: Iterable[dict[str, Any]], name: str, parse: Callable[[Any], str]
) -> str | None:
    """Return the first usable earlier answer to a question."""
    for config in configs:
        try:
            return parse(config.get(name))
        except ValueError:  # never answered, or no longer a valid answer
            continue
    return None


def _previous_band(
    configs: Iterable[dict[str, Any]], settings: Settings
) -> tuple[int, int]:
    """Return the last band that was chosen.

    Learning mode is skipped, because its band is always 0/100 (requirements §9a).
    """
    for config in configs:
        if config.get("mode") != Mode.GET_IT_DONE:
            continue
        band = (config.get("auto_cull_threshold"), config.get("auto_keep_threshold"))
        try:
            Settings(auto_cull_threshold=band[0], auto_keep_threshold=band[1])
        except ConfigError:  # not a valid band
            continue
        return band
    return settings.auto_cull_threshold, settings.auto_keep_threshold
