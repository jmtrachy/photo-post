import hashlib
import http.client
import io

import pytest

from photopost import models
from photopost.models import Model, ModelError, model_path

CONTENT = b"weights" * 1000
MODEL = Model(
    name="tiny.pt",
    url="https://example.test/tiny.pt",
    sha256=hashlib.sha256(CONTENT).hexdigest(),
    megabytes=1,
)


@pytest.fixture
def downloads(monkeypatch):
    """Answer downloads with `content`, and return the addresses asked for."""
    asked = []

    def urlopen(url, timeout):
        asked.append(url)
        return io.BytesIO(urlopen.content)

    urlopen.content = CONTENT
    asked_and_opener = (asked, urlopen)
    monkeypatch.setattr(models.urllib.request, "urlopen", urlopen)
    return asked_and_opener


def test_model_is_downloaded_once(tmp_path, downloads, capsys):
    asked, _ = downloads
    path = model_path(tmp_path, MODEL)
    assert path == tmp_path / "models" / "tiny.pt"
    assert path.read_bytes() == CONTENT
    assert "Downloading the model tiny.pt (1 MB, only once)" in capsys.readouterr().out

    assert model_path(tmp_path, MODEL) == path
    assert asked == [MODEL.url]
    assert capsys.readouterr().out == ""


def test_damaged_model_is_downloaded_again(tmp_path, downloads):
    path = model_path(tmp_path, MODEL)
    path.write_bytes(CONTENT[:100])
    assert model_path(tmp_path, MODEL).read_bytes() == CONTENT


def test_unexpected_file_is_refused(tmp_path, downloads):
    _, opener = downloads
    opener.content = b"something else"
    with pytest.raises(ModelError, match="isn't the expected file"):
        model_path(tmp_path, MODEL)
    assert list((tmp_path / "models").iterdir()) == []


def test_download_that_is_cut_off_is_reported(tmp_path, downloads, monkeypatch):
    class CutOff(io.BytesIO):
        def read(self, *_):
            raise http.client.IncompleteRead(b"weig")

    monkeypatch.setattr(models.urllib.request, "urlopen", lambda *_, **__: CutOff())
    with pytest.raises(ModelError, match="Can't download"):
        model_path(tmp_path, MODEL)
    assert list((tmp_path / "models").iterdir()) == []


def test_no_connection_is_reported(tmp_path, monkeypatch):
    def offline(*_, **__):
        raise OSError("no route")

    monkeypatch.setattr(models.urllib.request, "urlopen", offline)
    with pytest.raises(ModelError, match=r"no route.*internet connection"):
        model_path(tmp_path, MODEL)
    assert list((tmp_path / "models").iterdir()) == []
