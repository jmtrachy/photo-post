import http.client
import json
import threading
from datetime import datetime, timedelta

import pytest

from photopost import cli
from photopost.config import Settings
from photopost.previews import preview_path
from photopost.store import DUPLICATE, Decision, Exif, Photo, Source, Store
from photopost.viewer import review_photos, server
from photopost.viewer.server import ViewerServer

FIRST, SECOND, THIRD = ("a" * 64, "b" * 64, "c" * 64)
START = datetime(2026, 9, 12, 10, 30)


@pytest.fixture
def game(tmp_path):
    folder = tmp_path / "MTA vs Rush"
    folder.mkdir()
    for name in ("DSC_0001.JPG", "DSC_0002.JPG", "DSC_0003.NEF"):
        (folder / name).write_bytes(b"original")
    return folder


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "data" / "photopost.db") as store:
        yield store


@pytest.fixture
def run(store, game):
    """A run with three photos, saved out of order. The last has no preview."""
    run = store.create_run(game, {})
    for photo_hash, files, seconds in (
        (THIRD, {"nef_path": game / "DSC_0003.NEF"}, 2),
        (FIRST, {"jpg_path": game / "DSC_0001.JPG"}, 0),
        (SECOND, {"jpg_path": game / "DSC_0002.JPG"}, 1),
    ):
        captured_at = START + timedelta(seconds=seconds)
        photo = Photo(content_hash=photo_hash, captured_at=captured_at, **files)
        store.save_photo(run.id, photo)
    store.save_exif(FIRST, Exif(shutter_seconds=0.0005, aperture=2.8, iso=400))
    for photo_hash in (FIRST, SECOND):
        path = preview_path(store.data_dir, photo_hash)
        path.parent.mkdir(parents=True)
        path.write_bytes(b"preview " + photo_hash.encode())
    return run


@pytest.fixture
def viewer(store, run):
    with ViewerServer(store, run) as viewer:
        thread = threading.Thread(target=viewer.serve_forever, args=(0.01,))
        thread.start()
        yield viewer
        viewer.shutdown()
        thread.join()


def request(viewer, method, path, body=None, **headers):
    """Return the status, headers and body of the answer."""
    connection = http.client.HTTPConnection("127.0.0.1", viewer.server_port, timeout=5)
    headers = {name.replace("_", "-"): value for name, value in headers.items()}
    connection.request(method, path, body, headers)
    response = connection.getresponse()
    content = response.read()
    connection.close()
    return response.status, response.headers, content


def get_photos(viewer):
    status, _, body = request(viewer, "GET", "/api/photos")
    assert status == 200
    return json.loads(body)["photos"]


def decide(viewer, photo_hash, body, **headers):
    headers = {"Content_Type": "application/json"} | headers
    path = f"/api/photos/{photo_hash}/decision"
    return request(viewer, "POST", path, json.dumps(body), **headers)


def test_only_this_mac_can_connect(viewer):
    assert viewer.socket.getsockname()[0] == "127.0.0.1"


@pytest.mark.parametrize(
    ("path", "content_type"),
    [
        ("/", "text/html"),
        ("/viewer.css", "text/css"),
        ("/viewer.js", "text/javascript"),
    ],
)
def test_page_files(viewer, path, content_type):
    status, headers, body = request(viewer, "GET", path)
    assert status == 200
    assert headers.get_content_type() == content_type
    assert body


def test_photos_are_listed_in_shooting_order_with_camera_data(viewer):
    photos = get_photos(viewer)
    assert [photo["name"] for photo in photos] == [
        "DSC_0001.JPG",
        "DSC_0002.JPG",
        "DSC_0003.NEF",
    ]
    assert photos[0] == {
        "hash": FIRST,
        "name": "DSC_0001.JPG",
        "captured_at": "2026-09-12T10:30:00",
        "shutter_seconds": 0.0005,
        "aperture": 2.8,
        "iso": 400,
        "focal_length_mm": None,
        "camera_model": None,
        "decision": None,
        "cull_reason": None,
        "burst": None,
    }
    assert photos[1]["iso"] is None  # its camera data couldn't be read


def test_photos_say_where_they_are_in_their_burst(store, run):
    store.replace_bursts(run.id, "1", [[FIRST, SECOND], [THIRD]])
    with ViewerServer(store, run) as viewer:
        thread = threading.Thread(target=viewer.serve_forever, args=(0.01,))
        thread.start()
        photos = get_photos(viewer)
        viewer.shutdown()
        thread.join()
    assert [photo["burst"] for photo in photos] == [
        {"number": 1, "position": 1, "size": 2},
        {"number": 1, "position": 2, "size": 2},
        {"number": 2, "position": 1, "size": 1},
    ]


def test_preview_is_served_from_the_cache(viewer):
    status, headers, body = request(viewer, "GET", f"/previews/{FIRST}")
    assert (status, headers["Content-Type"]) == (200, "image/jpeg")
    assert body == b"preview " + FIRST.encode()


@pytest.mark.parametrize(
    "path",
    [
        f"/previews/{THIRD}",  # it has no preview
        f"/previews/{'d' * 64}",
        "/previews/../../photopost.db",
        "/previews/",
        "/nope",
        "/api/photos/",
    ],
)
def test_anything_else_is_not_found(viewer, path):
    assert request(viewer, "GET", path)[0] == 404


@pytest.mark.parametrize(
    ("body", "decision", "cull_reason"),
    [
        ({"decision": "keep"}, Decision.KEEP, None),
        ({"decision": "cull"}, Decision.CULL, None),
        (
            {"decision": "cull", "cull_reason": "duplicate"},
            Decision.CULL,
            DUPLICATE,
        ),
    ],
)
def test_decision_is_saved_as_a_human_one(
    viewer, store, run, body, decision, cull_reason
):
    status, _, answer = decide(viewer, SECOND, body)
    assert status == 200
    assert json.loads(answer) == {"decision": decision, "cull_reason": cull_reason}

    saved = store.get_decision(SECOND)
    assert (saved.decision, saved.cull_reason) == (decision, cull_reason)
    assert (saved.source, saved.run_id) == (Source.HUMAN, run.id)
    assert store.get_decision(FIRST) is None

    photo = get_photos(viewer)[1]  # as after reloading the page
    assert (photo["decision"], photo["cull_reason"]) == (decision, cull_reason)


def test_undo_makes_the_photo_unreviewed_and_keeps_the_history(viewer, store):
    decide(viewer, FIRST, {"decision": "cull"})
    status, _, answer = decide(viewer, FIRST, {"decision": "cleared"})
    assert status == 200
    assert json.loads(answer) == {"decision": None, "cull_reason": None}
    assert store.get_decision(FIRST) is None
    assert len(store.list_decision_history(FIRST)) == 2


def test_photo_without_a_preview_can_be_marked(viewer, store):
    assert decide(viewer, THIRD, {"decision": "keep"})[0] == 200
    assert store.get_decision(THIRD).decision == Decision.KEEP


@pytest.mark.parametrize(
    "body",
    [
        {},
        [],
        None,
        {"decision": "maybe"},
        {"decision": ["keep"]},
        {"decision": "cull", "cull_reason": "ugly"},
        {"decision": "cull", "cull_reason": ""},
        {"decision": "keep", "cull_reason": "duplicate"},
    ],
)
def test_invalid_decision_is_refused(viewer, store, body):
    assert decide(viewer, FIRST, body)[0] == 400
    assert store.list_decision_history(FIRST) == []


def test_invalid_request_body_is_refused(viewer, store):
    path = f"/api/photos/{FIRST}/decision"
    json_type = {"Content_Type": "application/json"}
    assert request(viewer, "POST", path, "{", **json_type)[0] == 400
    assert request(viewer, "POST", path, b"\xff", **json_type)[0] == 400
    assert request(viewer, "POST", path, " " * 2000, **json_type)[0] == 413
    length = json_type | {"Content_Length": "-1"}
    assert request(viewer, "POST", path, **length)[0] == 411
    assert store.list_decision_history(FIRST) == []


def test_decision_on_a_photo_outside_the_run_is_refused(viewer, store, game):
    other = store.create_run(game / "other", {})
    photo = Photo(content_hash="d" * 64, jpg_path=game / "other" / "DSC_0009.JPG")
    store.save_photo(other.id, photo)
    assert decide(viewer, photo.content_hash, {"decision": "keep"})[0] == 404
    assert store.get_decision(photo.content_hash) is None


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "evil.example"},
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Sec_Fetch_Site": "cross-site"},
        {"Sec_Fetch_Site": "same-site"},  # another server on this Mac
    ],
)
def test_other_websites_are_refused(viewer, store, headers):
    assert request(viewer, "GET", "/api/photos", **headers)[0] == 403
    assert request(viewer, "GET", f"/previews/{FIRST}", **headers)[0] == 403
    assert decide(viewer, FIRST, {"decision": "cull"}, **headers)[0] == 403
    assert store.get_decision(FIRST) is None


def test_link_to_the_page_can_be_followed_from_anywhere(viewer):
    assert request(viewer, "GET", "/", Sec_Fetch_Site="cross-site")[0] == 200
    assert request(viewer, "GET", "/", Host="evil.example")[0] == 403


def test_form_from_another_website_is_refused(viewer, store):
    """Browsers let any site send this type without asking."""
    answer = decide(viewer, FIRST, {"decision": "cull"}, Content_Type="text/plain")
    assert answer[0] == 415
    assert store.get_decision(FIRST) is None


def test_own_page_is_allowed(viewer):
    headers = {"Origin": viewer.url.rstrip("/"), "Sec_Fetch_Site": "same-origin"}
    assert decide(viewer, FIRST, {"decision": "keep"}, **headers)[0] == 200


def test_database_problem_is_reported_to_the_page(viewer, store):
    store.path.rename(store.path.with_suffix(".moved"))
    store.path.write_text("not a database, just some text " * 100)
    status, _, answer = decide(viewer, FIRST, {"decision": "keep"})
    assert status == 500
    assert "database" in json.loads(answer)["error"]


def test_photo_files_are_left_untouched(viewer, game):
    before = {path: path.stat().st_mtime_ns for path in game.iterdir()}
    get_photos(viewer)
    request(viewer, "GET", f"/previews/{FIRST}")
    decide(viewer, FIRST, {"decision": "cull"})
    assert {path: path.stat().st_mtime_ns for path in game.iterdir()} == before
    assert all(path.read_bytes() == b"original" for path in before)


def test_review_step_opens_the_page_and_ends_with_ctrl_c(
    store, run, monkeypatch, capsys
):
    opened = []

    def interrupt(self):
        raise KeyboardInterrupt

    monkeypatch.setattr(server.webbrowser, "open", opened.append)
    monkeypatch.setattr(ViewerServer, "serve_forever", interrupt)
    store.add_human_decision(FIRST, run.id, Decision.KEEP)
    review_photos(store, run)

    output = capsys.readouterr().out
    [url] = opened
    assert url.startswith("http://127.0.0.1:")
    assert url in output
    assert "2 photos left" in output

    for photo_hash in (SECOND, THIRD):
        store.add_human_decision(photo_hash, run.id, Decision.CULL)
    review_photos(store, run)
    assert "Every photo has a decision" in capsys.readouterr().out


def test_review_is_the_last_step():
    assert cli.steps(Settings())[-1] == ("Review", review_photos)
