"""Global settings and the configuration of a single run."""

import math
import tomllib
from dataclasses import asdict, dataclass, fields
from enum import StrEnum
from pathlib import Path
from typing import Any, Self

# Every score and threshold is on this scale.
MIN_SCORE = 0
MAX_SCORE = 100
MAX_GAP_SECONDS = 60

# Defaults, used for anything the settings file doesn't override.
DEFAULT_CONFIG_PATH = Path("~/photopost/config.toml")
DEFAULT_DATA_DIR = Path("~/photopost/data")
DEFAULT_AUTO_CULL_THRESHOLD = 0  # cull without review below this score
DEFAULT_AUTO_KEEP_THRESHOLD = 100  # keep without review above this score
DEFAULT_BURST_GAP_SECONDS = 0.75  # photos at most this far apart are one burst
DEFAULT_TEAM_SHOT_CUTOFF = 4  # this many identified players or more is a team shot


class ConfigError(ValueError):
    """A setting or run option is missing, unknown or invalid."""


class Mode(StrEnum):
    LEARNING = "learning"
    GET_IT_DONE = "get_it_done"


@dataclass(frozen=True, kw_only=True)
class Settings:
    """Settings that apply to every run, before any per-run choices."""

    auto_cull_threshold: int = DEFAULT_AUTO_CULL_THRESHOLD
    auto_keep_threshold: int = DEFAULT_AUTO_KEEP_THRESHOLD
    team_shot_cutoff: int = DEFAULT_TEAM_SHOT_CUTOFF
    burst_gap_seconds: float = DEFAULT_BURST_GAP_SECONDS
    data_dir: Path = DEFAULT_DATA_DIR

    def __post_init__(self) -> None:
        _check_band(self.auto_cull_threshold, self.auto_keep_threshold)
        _check_int("team_shot_cutoff", self.team_shot_cutoff)
        if self.team_shot_cutoff < 2:
            raise ConfigError(
                f"team_shot_cutoff must be at least 2, got {self.team_shot_cutoff}"
            )
        _check_seconds("burst_gap_seconds", self.burst_gap_seconds)
        data_dir = _to_path("data_dir", self.data_dir)
        if not data_dir.is_absolute():
            raise ConfigError(
                f"data_dir must be an absolute path or start with ~, got {data_dir}"
            )
        object.__setattr__(self, "data_dir", data_dir)


@dataclass(frozen=True, kw_only=True)
class RunConfig:
    """The choices made for one run on one game folder.

    Learning mode reviews every photo, so its band is always 0/100 whatever
    thresholds are passed in (requirements §9a).
    """

    game_folder: Path
    team_name: str
    field_kit_color: str
    keeper_kit_color: str
    opponent_kit_color: str
    mode: Mode
    auto_cull_threshold: int = DEFAULT_AUTO_CULL_THRESHOLD
    auto_keep_threshold: int = DEFAULT_AUTO_KEEP_THRESHOLD

    def __post_init__(self) -> None:
        # The folder may be on an unplugged drive, so don't require it to exist.
        game_folder = _to_path("game_folder", self.game_folder).absolute()
        object.__setattr__(self, "game_folder", game_folder)

        for name in (
            "team_name",
            "field_kit_color",
            "keeper_kit_color",
            "opponent_kit_color",
        ):
            object.__setattr__(self, name, _to_text(name, getattr(self, name)))

        try:
            mode = Mode(self.mode)
        except ValueError:
            options = ", ".join(Mode)
            raise ConfigError(
                f"mode must be one of: {options}; got {self.mode!r}"
            ) from None
        object.__setattr__(self, "mode", mode)

        _check_band(self.auto_cull_threshold, self.auto_keep_threshold)
        if mode is Mode.LEARNING:
            object.__setattr__(self, "auto_cull_threshold", MIN_SCORE)
            object.__setattr__(self, "auto_keep_threshold", MAX_SCORE)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-ready snapshot that `from_dict` can read back."""
        return asdict(self) | {
            "game_folder": str(self.game_folder),
            "mode": self.mode.value,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        return _build(cls, data)


def load_settings(path: Path = DEFAULT_CONFIG_PATH) -> Settings:
    """Load settings from a TOML file, using defaults for anything it leaves out.

    A missing file means all defaults. Nothing is created on disk.
    """
    path = path.expanduser()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Settings()
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"Can't read settings from {path}: {error}") from error
    try:
        return _build(Settings, data)
    except ConfigError as error:
        raise ConfigError(f"Invalid settings in {path}: {error}") from error


def _build[T](cls: type[T], data: dict[str, Any]) -> T:
    unknown = sorted(data.keys() - {field.name for field in fields(cls)})
    if unknown:
        raise ConfigError(f"unknown option: {', '.join(unknown)}")
    try:
        return cls(**data)
    except TypeError as error:  # a required field is missing
        raise ConfigError(str(error)) from error


def _check_int(name: str, value: Any) -> None:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ConfigError(f"{name} must be a whole number, got {value!r}")


def _check_seconds(name: str, value: Any) -> None:
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise ConfigError(f"{name} must be a number, got {value!r}")
    if not (math.isfinite(value) and 0 < value <= MAX_GAP_SECONDS):
        raise ConfigError(
            f"{name} must be more than 0 and at most {MAX_GAP_SECONDS}, got {value}"
        )


def _check_band(auto_cull: Any, auto_keep: Any) -> None:
    for name, value in (
        ("auto_cull_threshold", auto_cull),
        ("auto_keep_threshold", auto_keep),
    ):
        _check_int(name, value)
        if not MIN_SCORE <= value <= MAX_SCORE:
            raise ConfigError(
                f"{name} must be from {MIN_SCORE} to {MAX_SCORE}, got {value}"
            )
    if auto_cull > auto_keep:
        raise ConfigError(
            f"auto_cull_threshold ({auto_cull}) can't be higher than "
            f"auto_keep_threshold ({auto_keep})"
        )


def _to_path(name: str, value: Any) -> Path:
    if not isinstance(value, str | Path) or not str(value).strip():
        raise ConfigError(f"{name} must be a path, got {value!r}")
    try:
        return Path(value).expanduser()
    except RuntimeError as error:  # ~someone who doesn't exist
        raise ConfigError(f"{name}: {error}") from error


def _to_text(name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{name} must be text and can't be empty, got {value!r}")
    return value.strip()
