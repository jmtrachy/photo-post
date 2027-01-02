"""Serve the review page to a browser on this Mac.

It shows photos from the preview cache, and never opens the photo files.
"""

import json
import sqlite3
import sys
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Any

from photopost.previews import preview_path
from photopost.store import (
    DUPLICATE,
    Decision,
    Photo,
    ReviewDecision,
    Run,
    Store,
    StoreError,
)
from photopost.terminal import count_photos, say

ADDRESS = "127.0.0.1"  # only this Mac can connect
MAX_BODY_BYTES = 1000
PREVIEW_CACHE_SECONDS = 3600

JSON_TYPE = "application/json"
PAGE_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/viewer.css": ("viewer.css", "text/css; charset=utf-8"),
    "/viewer.js": ("viewer.js", "text/javascript; charset=utf-8"),
}
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'"
    ),
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


def review_photos(store: Store, run: Run) -> None:
    """Open the review page, and serve it until the user presses Ctrl-C."""
    with ViewerServer(store, run) as server:
        say(f"Review your photos at {server.url}")
        say("Press Ctrl-C here when you're finished.")
        try:
            webbrowser.open(server.url)
            server.serve_forever()
        except KeyboardInterrupt:
            print()  # the terminal shows ^C on the current line

    left = sum(
        store.get_decision(photo.content_hash) is None
        for photo in store.list_photos(run.id)
    )
    if left:
        say(f"{count_photos(left)} left. Run the same command again to continue.")
    else:
        say("Every photo has a decision.")


class ViewerServer(ThreadingHTTPServer):
    """Serves one run. Browsers hold spare connections open, hence the threads."""

    def __init__(self, store: Store, run: Run, port: int = 0) -> None:
        """Start listening. Port 0 picks a free one."""
        self.database = store.path
        self.data_dir = store.data_dir
        self.run = run
        self.photos = store.list_photos(run.id)
        self.hashes = {photo.content_hash for photo in self.photos}
        self.bursts = {
            photo_hash: {"number": number, "position": position, "size": len(burst)}
            for number, burst in enumerate(store.list_bursts(run.id), start=1)
            for position, photo_hash in enumerate(burst, start=1)
        }
        page = resources.files("photopost.viewer") / "page"
        self.page = {
            path: ((page / name).read_bytes(), content_type)
            for path, (name, content_type) in PAGE_FILES.items()
        }
        super().__init__((ADDRESS, port), _Handler)
        self.host = f"{ADDRESS}:{self.server_port}"
        self.url = f"http://{self.host}/"

    def open_store(self) -> Store:
        # A database connection belongs to one thread, so each request opens one.
        return Store(self.database)

    def handle_error(self, request: Any, client_address: Any) -> None:
        # Browsers drop requests they no longer need, which isn't a problem.
        if not isinstance(sys.exception(), ConnectionError):
            super().handle_error(request, client_address)


class _RequestError(Exception):
    """The request can't be answered. The message is sent to the page."""

    def __init__(self, status: HTTPStatus, message: str) -> None:
        super().__init__(message)
        self.status = status


class _Handler(BaseHTTPRequestHandler):
    server: ViewerServer

    def do_GET(self) -> None:
        self._answer(self._get)

    def do_POST(self) -> None:
        self._answer(self._post)

    def log_message(self, *_: Any) -> None:
        pass  # a line per request would bury the run's own output

    def _answer(self, respond: Any) -> None:
        try:
            self._check_sender()
            respond()
        except _RequestError as error:
            self._send_json({"error": str(error)}, error.status)
        except (StoreError, sqlite3.Error) as error:
            self._send_json(
                {"error": f"The database can't be used: {error}"},
                HTTPStatus.INTERNAL_SERVER_ERROR,
            )

    def _check_sender(self) -> None:
        """Refuse requests made by other websites open in the same browser.

        The Host check stops a site whose own name was pointed at this Mac. The
        page itself holds no data, so a link to it may be followed from anywhere.
        """
        own_origin = f"http://{self.server.host}"
        site = self.headers.get("Sec-Fetch-Site", "none")
        origin = self.headers.get("Origin", own_origin)
        from_elsewhere = site not in ("none", "same-origin") or origin != own_origin
        is_page = self.command == "GET" and self.path in self.server.page
        if self.headers.get("Host") != self.server.host or (
            from_elsewhere and not is_page
        ):
            raise _RequestError(HTTPStatus.FORBIDDEN, "Not allowed")

    def _get(self) -> None:
        if self.path in self.server.page:
            self._send(*self.server.page[self.path])
        elif self.path == "/api/photos":
            self._send_json(self._photo_list())
        elif self.path.startswith("/previews/"):
            self._send_preview(self.path.removeprefix("/previews/"))
        else:
            raise _RequestError(HTTPStatus.NOT_FOUND, "Not found")

    def _post(self) -> None:
        match self.path.split("/"):
            case ["", "api", "photos", photo_hash, "decision"]:
                self._save_decision(photo_hash)
            case _:
                raise _RequestError(HTTPStatus.NOT_FOUND, "Not found")

    def _photo_list(self) -> dict[str, Any]:
        with self.server.open_store() as store:
            photos = [
                _photo_values(store, photo)
                | {"burst": self.server.bursts.get(photo.content_hash)}
                for photo in self.server.photos
            ]
        return {"game": self.server.run.game_folder.name, "photos": photos}

    def _send_preview(self, photo_hash: str) -> None:
        self._check_photo(photo_hash)
        try:
            preview = preview_path(self.server.data_dir, photo_hash).read_bytes()
        except OSError:
            raise _RequestError(
                HTTPStatus.NOT_FOUND, "This photo has no preview"
            ) from None
        # A preview never changes, because its name comes from the photo's content.
        self._send(
            preview, "image/jpeg", cache=f"private, max-age={PREVIEW_CACHE_SECONDS}"
        )

    def _save_decision(self, photo_hash: str) -> None:
        self._check_photo(photo_hash)
        decision, cull_reason = _parse_decision(self._read_json())
        with self.server.open_store() as store:
            store.add_human_decision(
                photo_hash, self.server.run.id, decision, cull_reason=cull_reason
            )
            saved = _decision_values(store.get_decision(photo_hash))
        self._send_json(saved)

    def _check_photo(self, photo_hash: str) -> None:
        if photo_hash not in self.server.hashes:
            raise _RequestError(HTTPStatus.NOT_FOUND, "This photo isn't in the run")

    def _read_json(self) -> Any:
        # Other websites can't send this type without asking first.
        if self.headers.get_content_type() != JSON_TYPE:
            raise _RequestError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Expected JSON")
        length = self.headers.get("Content-Length", "")
        if not (length.isascii() and length.isdigit()):
            raise _RequestError(HTTPStatus.LENGTH_REQUIRED, "Expected a length")
        if int(length) > MAX_BODY_BYTES:
            raise _RequestError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Too long")
        try:
            return json.loads(self.rfile.read(int(length)))
        except ValueError:
            raise _RequestError(HTTPStatus.BAD_REQUEST, "Not valid JSON") from None

    def _send_json(self, values: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
        self._send(json.dumps(values).encode(), JSON_TYPE, status)

    def _send(
        self,
        body: bytes,
        content_type: str,
        status: HTTPStatus = HTTPStatus.OK,
        cache: str = "no-store",
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)


def _parse_decision(values: Any) -> tuple[Decision, str | None]:
    """Return the decision and cull reason in a request."""
    if not isinstance(values, dict):
        raise _RequestError(HTTPStatus.BAD_REQUEST, "Expected a decision")
    try:
        decision = Decision(values.get("decision"))
    except ValueError:
        raise _RequestError(HTTPStatus.BAD_REQUEST, "Unknown decision") from None
    cull_reason = values.get("cull_reason")
    if cull_reason is not None and (
        decision != Decision.CULL or cull_reason != DUPLICATE
    ):
        raise _RequestError(HTTPStatus.BAD_REQUEST, "Unknown cull reason")
    return decision, cull_reason


def _photo_values(store: Store, photo: Photo) -> dict[str, Any]:
    exif = store.get_exif(photo.content_hash)
    return {
        "hash": photo.content_hash,
        "name": (photo.jpg_path or photo.nef_path).name,
        "captured_at": photo.captured_at.isoformat() if photo.captured_at else None,
        "shutter_seconds": exif.shutter_seconds if exif else None,
        "aperture": exif.aperture if exif else None,
        "iso": exif.iso if exif else None,
        "focal_length_mm": exif.focal_length_mm if exif else None,
        "camera_model": exif.camera_model if exif else None,
        **_decision_values(store.get_decision(photo.content_hash)),
    }


def _decision_values(decision: ReviewDecision | None) -> dict[str, str | None]:
    return {
        "decision": decision.decision if decision else None,
        "cull_reason": decision.cull_reason if decision else None,
    }
