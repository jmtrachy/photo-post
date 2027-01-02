"""Draw what the detector found on copies of a game's previews, to check by eye.

Usage: uv run tools/draw_detections.py <game folder> <new folder for the copies>

Run `photopost run` on the game first. Photos and previews are only read.
"""

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from photopost.analysis import producer_versions
from photopost.checks import CHECKS
from photopost.cli import DATABASE_NAME, CommandError, real_path
from photopost.config import ConfigError, load_settings
from photopost.detection import BALL
from photopost.previews import preview_path
from photopost.store import Detection, Store, StoreError

SURE = 0.25  # boxes with less confidence are drawn in gray


def draw(image: Image.Image, detections: list[Detection]) -> None:
    pen = ImageDraw.Draw(image)
    for found in sorted(detections, key=lambda found: found.confidence):
        color = "yellow" if found.label == BALL else "red"
        if found.confidence < SURE:
            color = "gray"
        left, top = found.box.left * image.width, found.box.top * image.height
        right = left + found.box.width * image.width
        bottom = top + found.box.height * image.height
        pen.rectangle((left, top, right, bottom), outline=color, width=3)
        pen.text((left + 6, top + 4), f"{found.confidence:.2f}", color, font_size=24)


def draw_game(store: Store, game_folder: Path, output: Path) -> int:
    """Write a copy of each preview with its boxes. Return how many there are."""
    run = store.find_run(game_folder)
    if run is None:
        sys.exit(f"Run photopost on {game_folder} first")
    version = producer_versions(CHECKS)["objects"]
    finished = store.list_finished(run.id, version)
    photos = [
        (number, photo, preview_path(store.data_dir, photo.content_hash))
        for number, photo in enumerate(store.list_photos(run.id), start=1)
        if photo.content_hash in finished
    ]
    photos = [entry for entry in photos if entry[2].exists()]
    if not photos:
        sys.exit("Nothing to draw: run photopost on the game again first")

    output.mkdir(parents=True)  # fails if it exists, so nothing is overwritten
    for number, photo, preview in photos:
        with Image.open(preview) as image:
            copy = image.convert("RGB")
        draw(copy, store.list_detections(photo.content_hash, version))
        name = (photo.jpg_path or photo.nef_path).stem
        copy.save(output / f"{number:04}_{name}.jpg", quality=85)
    return len(photos)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("game", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    if options.output.exists():
        sys.exit(f"{options.output} already exists. Choose a new folder.")
    try:
        game_folder = real_path(options.game)
        with Store(load_settings().data_dir / DATABASE_NAME) as store:
            drawn = draw_game(store, game_folder, options.output)
    except (CommandError, ConfigError, StoreError, OSError) as error:
        sys.exit(str(error))
    print(f"Wrote {drawn} pictures to {options.output}")


if __name__ == "__main__":
    main()
