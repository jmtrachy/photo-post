"""Download the machine learning models, once, into the data folder."""

import hashlib
import http.client
import os
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from photopost.terminal import say

TIMEOUT_SECONDS = 30  # without any data arriving
CHUNK_BYTES = 1 << 20


class ModelError(Exception):
    """A model can't be downloaded or saved. The message is shown to the user."""


@dataclass(frozen=True, kw_only=True)
class Model:
    """A published model file. The hash makes sure it's exactly the one we chose."""

    name: str
    url: str
    sha256: str
    megabytes: int


def model_path(data_dir: Path, model: Model) -> Path:
    """Return the model's file, downloading it if it's missing or damaged."""
    path = data_dir / "models" / model.name
    if path.is_file():
        with path.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() == model.sha256:
                return path
    say(f"Downloading the model {model.name} ({model.megabytes} MB, only once)")
    _download(model, path)
    return path


def _download(model: Model, path: Path) -> None:
    """Write the file under another name first, so a model is never half written."""
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    digest = hashlib.sha256()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with (
                urllib.request.urlopen(model.url, timeout=TIMEOUT_SECONDS) as response,
                temporary.open("wb") as file,
            ):
                while chunk := response.read(CHUNK_BYTES):
                    digest.update(chunk)
                    file.write(chunk)
            if digest.hexdigest() != model.sha256:
                raise ModelError(
                    f"The download of {model.name} isn't the expected file. Try again."
                )
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    # No connection, a download that was cut off, or a full disk.
    except (OSError, http.client.HTTPException) as error:
        raise ModelError(
            f"Can't download the model {model.name}: {error}. "
            "It needs an internet connection the first time."
        ) from error
