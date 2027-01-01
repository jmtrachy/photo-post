"""How steps talk to the user."""

from collections.abc import Sequence

MAX_LISTED = 10  # names shown per message, so a bad folder can't flood the terminal


def say(text: str) -> None:
    """Print a line that belongs to the current step."""
    print(f"      {text}", flush=True)


def count_photos(photos: int) -> str:
    return f"{photos:,} photo{'' if photos == 1 else 's'}"


def shortened(lines: Sequence[str]) -> list[str]:
    """Return the first lines, and how many more there are."""
    if len(lines) <= MAX_LISTED:
        return list(lines)
    return [*lines[:MAX_LISTED], f"… and {len(lines) - MAX_LISTED:,} more"]
