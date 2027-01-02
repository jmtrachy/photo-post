"""Read and write the database."""

import json
import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import astuple
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Self

from photopost.store.migrate import StoreError, migrate
from photopost.store.records import (
    Box,
    Correction,
    Decision,
    Detection,
    Exif,
    Flag,
    MachineDecision,
    Metric,
    Photo,
    ReviewDecision,
    Run,
    Source,
)


class Store:
    """An open database. Use it as a context manager, or call `close`.

    Every write is saved immediately. Wrap many writes in `transaction()` to save
    them together, which is also much faster.
    """

    def __init__(self, path: Path) -> None:
        """Open the database at `path`, creating or upgrading it if needed."""
        path = path.expanduser()
        self.path = path
        self.data_dir = path.parent  # derived files, such as previews, go here too
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(path, autocommit=True)
        except (OSError, sqlite3.Error) as error:
            raise StoreError(f"Can't open the database {path}: {error}") from error
        try:
            self._db.row_factory = sqlite3.Row
            self._db.execute("PRAGMA foreign_keys = ON")
            migrate(self._db)
        except sqlite3.Error as error:
            self._db.close()
            raise StoreError(f"Can't open the database {path}: {error}") from error
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Save everything in the block, or nothing if it raises. Can be nested."""
        if self._db.in_transaction:
            begin, commit = "SAVEPOINT nested", "RELEASE nested"
            rollback = ["ROLLBACK TO nested", "RELEASE nested"]
        else:
            begin, commit, rollback = "BEGIN IMMEDIATE", "COMMIT", ["ROLLBACK"]
        self._db.execute(begin)
        try:
            yield
            self._db.execute(commit)
        except BaseException:
            # SQLite has already rolled back after some errors, such as a full disk.
            if self._db.in_transaction:
                for statement in rollback:
                    self._db.execute(statement)
            raise

    # Runs

    def create_run(self, game_folder: Path, config: dict[str, Any]) -> Run:
        now = _now()
        cursor = self._db.execute(
            "INSERT INTO runs (game_folder, config, created_at, updated_at) "
            "VALUES (?, ?, ?, ?)",
            (str(game_folder), json.dumps(config), now, now),
        )
        return self.get_run(cursor.lastrowid)

    def update_run_config(self, run_id: int, config: dict[str, Any]) -> None:
        cursor = self._db.execute(
            "UPDATE runs SET config = ?, updated_at = ? WHERE id = ?",
            (json.dumps(config), _now(), run_id),
        )
        if cursor.rowcount == 0:
            raise KeyError(f"no run {run_id}")

    def get_run(self, run_id: int) -> Run:
        row = self._one("SELECT * FROM runs WHERE id = ?", run_id)
        if row is None:
            raise KeyError(f"no run {run_id}")
        return _run(row)

    def find_run(self, game_folder: Path) -> Run | None:
        """Return the latest run on a folder."""
        row = self._one(
            "SELECT * FROM runs WHERE game_folder = ? ORDER BY id DESC LIMIT 1",
            str(game_folder),
        )
        return _run(row) if row else None

    def list_runs(self) -> list[Run]:
        """Return every run, the one whose config changed last first."""
        rows = self._all("SELECT * FROM runs ORDER BY updated_at DESC, id DESC")
        return [_run(row) for row in rows]

    # Photos

    def save_photo(self, run_id: int, photo: Photo) -> None:
        """Register a photo in a run, or update where its files are.

        A missing path or capture time doesn't erase one that's already known, so
        a recorded path may be to a file that no longer exists.
        """
        captured_at = None
        if photo.captured_at is not None:
            if photo.captured_at.tzinfo is not None:
                raise ValueError("captured_at is camera time and can't have a zone")
            # A fixed width, so that sorting the text sorts by time.
            captured_at = photo.captured_at.isoformat(timespec="microseconds")
        with self.transaction():
            self._db.execute(
                "INSERT INTO photos "
                "(content_hash, jpg_path, nef_path, captured_at, created_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (content_hash) DO UPDATE SET "
                "jpg_path = COALESCE(excluded.jpg_path, jpg_path), "
                "nef_path = COALESCE(excluded.nef_path, nef_path), "
                "captured_at = COALESCE(excluded.captured_at, captured_at)",
                (
                    photo.content_hash,
                    _path_text(photo.jpg_path),
                    _path_text(photo.nef_path),
                    captured_at,
                    _now(),
                ),
            )
            self._db.execute(
                "INSERT INTO run_photos (run_id, photo_hash) VALUES (?, ?) "
                "ON CONFLICT DO NOTHING",
                (run_id, photo.content_hash),
            )

    def set_run_photos(self, run_id: int, photos: Iterable[Photo]) -> int:
        """Make these the run's photos, and return how many left the run.

        A photo that leaves keeps its record, analysis and decisions. It only loses
        its place in this run and its bursts.
        """
        photos = list(photos)
        with self.transaction():
            before = {photo.content_hash for photo in self.list_photos(run_id)}
            for photo in photos:
                self.save_photo(run_id, photo)
            removed = before - {photo.content_hash for photo in photos}
            for table in ("bursts", "run_photos"):
                self._db.executemany(
                    f"DELETE FROM {table} WHERE run_id = ? AND photo_hash = ?",
                    [(run_id, photo_hash) for photo_hash in removed],
                )
        return len(removed)

    def get_photo(self, photo_hash: str) -> Photo | None:
        row = self._one("SELECT * FROM photos WHERE content_hash = ?", photo_hash)
        return _photo(row) if row else None

    def list_photos(self, run_id: int) -> list[Photo]:
        """Return a run's photos in shooting order, unknown times last."""
        rows = self._all(
            "SELECT p.* FROM photos AS p "
            "JOIN run_photos AS r ON r.photo_hash = p.content_hash "
            "WHERE r.run_id = ? "
            "ORDER BY p.captured_at IS NULL, p.captured_at, "
            "COALESCE(p.jpg_path, p.nef_path)",
            run_id,
        )
        return [_photo(row) for row in rows]

    # Machine values

    def save_exif(self, photo_hash: str, exif: Exif) -> None:
        self._db.execute(
            "INSERT INTO exif (photo_hash, shutter_seconds, aperture, iso, "
            "focal_length_mm, camera_model, width, height, orientation) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (photo_hash) DO UPDATE SET "
            "shutter_seconds = excluded.shutter_seconds, "
            "aperture = excluded.aperture, iso = excluded.iso, "
            "focal_length_mm = excluded.focal_length_mm, "
            "camera_model = excluded.camera_model, width = excluded.width, "
            "height = excluded.height, orientation = excluded.orientation",
            (photo_hash, *astuple(exif)),
        )

    def get_exif(self, photo_hash: str) -> Exif | None:
        row = self._one("SELECT * FROM exif WHERE photo_hash = ?", photo_hash)
        if row is None:
            return None
        values = dict(row)
        del values["photo_hash"]
        return Exif(**values)

    def replace_bursts(
        self, run_id: int, producer_version: str, bursts: Iterable[Sequence[str]]
    ) -> None:
        """Replace a run's grouping. Each burst is its photo hashes in order."""
        with self.transaction():
            self._db.execute("DELETE FROM bursts WHERE run_id = ?", (run_id,))
            self._db.executemany(
                "INSERT INTO bursts (run_id, photo_hash, burst_number, position, "
                "producer_version) VALUES (?, ?, ?, ?, ?)",
                [
                    (run_id, photo_hash, number, position, producer_version)
                    for number, burst in enumerate(bursts, start=1)
                    for position, photo_hash in enumerate(burst, start=1)
                ],
            )

    def list_bursts(self, run_id: int) -> list[list[str]]:
        """Return each burst's photo hashes, in shooting order."""
        bursts: dict[int, list[str]] = {}
        for row in self._all(
            "SELECT burst_number, photo_hash FROM bursts WHERE run_id = ? "
            "ORDER BY burst_number, position",
            run_id,
        ):
            bursts.setdefault(row["burst_number"], []).append(row["photo_hash"])
        return list(bursts.values())

    def replace_detections(
        self, photo_hash: str, producer_version: str, detections: Iterable[Detection]
    ) -> None:
        """Replace what one detector version found in a photo."""
        with self.transaction():
            self._db.execute(
                "DELETE FROM detections WHERE photo_hash = ? AND producer_version = ?",
                (photo_hash, producer_version),
            )
            self._db.executemany(
                "INSERT INTO detections (photo_hash, producer_version, label, "
                "confidence, box_left, box_top, box_width, box_height) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (photo_hash, producer_version, d.label, d.confidence)
                    + astuple(d.box)
                    for d in detections
                ],
            )

    def list_detections(
        self, photo_hash: str, producer_version: str
    ) -> list[Detection]:
        rows = self._all(
            "SELECT * FROM detections WHERE photo_hash = ? AND producer_version = ? "
            "ORDER BY id",
            photo_hash,
            producer_version,
        )
        return [
            Detection(
                label=row["label"],
                confidence=row["confidence"],
                box=Box(
                    row["box_left"],
                    row["box_top"],
                    row["box_width"],
                    row["box_height"],
                ),
            )
            for row in rows
        ]

    def save_metric(self, photo_hash: str, metric: Metric) -> None:
        """Save a score, replacing one from the same version of the metric."""
        self._db.execute(
            "INSERT INTO metrics "
            "(photo_hash, name, producer_version, raw_value, score, passed) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (photo_hash, name, producer_version) DO UPDATE SET "
            "raw_value = excluded.raw_value, score = excluded.score, "
            "passed = excluded.passed",
            (
                photo_hash,
                metric.name,
                metric.producer_version,
                metric.raw_value,
                metric.score,
                metric.passed,
            ),
        )

    def list_metrics(self, photo_hash: str) -> list[Metric]:
        """Return every version of every metric for a photo."""
        rows = self._all(
            "SELECT * FROM metrics WHERE photo_hash = ? "
            "ORDER BY name, producer_version",
            photo_hash,
        )
        return [
            Metric(
                name=row["name"],
                producer_version=row["producer_version"],
                raw_value=row["raw_value"],
                score=row["score"],
                passed=bool(row["passed"]),
            )
            for row in rows
        ]

    def replace_flags(
        self,
        photo_hash: str,
        producer: str,
        producer_version: str,
        confidences: dict[str, float],
    ) -> None:
        """Replace the flags one version of a check raised: reason to confidence."""
        with self.transaction():
            self._db.execute(
                "DELETE FROM flags "
                "WHERE photo_hash = ? AND producer = ? AND producer_version = ?",
                (photo_hash, producer, producer_version),
            )
            self._db.executemany(
                "INSERT INTO flags "
                "(photo_hash, producer, producer_version, reason, confidence) "
                "VALUES (?, ?, ?, ?, ?)",
                [
                    (photo_hash, producer, producer_version, reason, confidence)
                    for reason, confidence in confidences.items()
                ],
            )

    def list_flags(self, photo_hash: str) -> list[Flag]:
        """Return the flags from every version of every check."""
        rows = self._all(
            "SELECT * FROM flags WHERE photo_hash = ? "
            "ORDER BY producer, producer_version, reason",
            photo_hash,
        )
        return [
            Flag(
                producer=row["producer"],
                producer_version=row["producer_version"],
                reason=row["reason"],
                confidence=row["confidence"],
            )
            for row in rows
        ]

    def mark_finished(self, photo_hash: str, producer_version: str) -> None:
        """Record that a check is done with a photo, even if it found nothing."""
        self._db.execute(
            "INSERT INTO finished_checks (photo_hash, producer_version, finished_at) "
            "VALUES (?, ?, ?) "
            "ON CONFLICT (photo_hash, producer_version) DO UPDATE SET "
            "finished_at = excluded.finished_at",
            (photo_hash, producer_version, _now()),
        )

    def list_finished(self, run_id: int, producer_version: str) -> set[str]:
        """Return the photos in a run that a check is done with."""
        rows = self._all(
            "SELECT f.photo_hash FROM finished_checks AS f "
            "JOIN run_photos AS r ON r.photo_hash = f.photo_hash "
            "WHERE r.run_id = ? AND f.producer_version = ?",
            run_id,
            producer_version,
        )
        return {row["photo_hash"] for row in rows}

    def save_machine_decision(self, photo_hash: str, decision: MachineDecision) -> None:
        """Save a recommendation, replacing one from the same rules version."""
        self._db.execute(
            "INSERT INTO machine_decisions "
            "(photo_hash, rules_version, decision, total_score, reasons, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (photo_hash, rules_version) DO UPDATE SET "
            "decision = excluded.decision, total_score = excluded.total_score, "
            "reasons = excluded.reasons, created_at = excluded.created_at",
            (
                photo_hash,
                decision.rules_version,
                decision.decision,
                decision.total_score,
                json.dumps(decision.reasons),
                _now(),
            ),
        )

    def get_machine_decision(
        self, photo_hash: str, rules_version: str
    ) -> MachineDecision | None:
        row = self._one(
            "SELECT * FROM machine_decisions "
            "WHERE photo_hash = ? AND rules_version = ?",
            photo_hash,
            rules_version,
        )
        if row is None:
            return None
        return MachineDecision(
            rules_version=row["rules_version"],
            decision=Decision(row["decision"]),
            total_score=row["total_score"],
            reasons=tuple(json.loads(row["reasons"])),
        )

    # Decisions

    def add_human_decision(
        self,
        photo_hash: str,
        run_id: int,
        decision: Decision,
        *,
        cull_reason: str | None = None,
        rules_version: str | None = None,
    ) -> None:
        """Record a person's decision. It applies from now on, in every run.

        Earlier decisions stay as history. `Decision.CLEARED` makes the photo
        unreviewed again. `rules_version` is the recommendation the person saw.
        """
        self._db.execute(
            "INSERT INTO human_decisions (photo_hash, run_id, decision, source, "
            "cull_reason, rules_version, created_at) "
            "VALUES (?, ?, ?, 'human', ?, ?, ?)",
            (photo_hash, run_id, decision, cull_reason, rules_version, _now()),
        )

    def save_auto_decision(
        self, photo_hash: str, run_id: int, decision: Decision, *, rules_version: str
    ) -> None:
        """Record the auto-decide band's decision, replacing its earlier one.

        It only applies to a photo that no person has decided on or cleared.
        """
        self._db.execute(
            "INSERT INTO human_decisions "
            "(photo_hash, run_id, decision, source, rules_version, created_at) "
            "VALUES (?, ?, ?, 'auto', ?, ?) "
            "ON CONFLICT (photo_hash) WHERE source = 'auto' DO UPDATE SET "
            "run_id = excluded.run_id, decision = excluded.decision, "
            "rules_version = excluded.rules_version, "
            "created_at = excluded.created_at",
            (photo_hash, run_id, decision, rules_version, _now()),
        )

    def delete_auto_decisions(self, run_id: int) -> None:
        """Forget a run's auto decisions, for example when its band changes."""
        self._db.execute(
            "DELETE FROM human_decisions WHERE run_id = ? AND source = 'auto'",
            (run_id,),
        )

    def get_decision(self, photo_hash: str) -> ReviewDecision | None:
        """Return the decision that applies, or None if the photo is unreviewed."""
        row = self._one(
            "SELECT * FROM current_decisions WHERE photo_hash = ?", photo_hash
        )
        return _review_decision(row) if row else None

    def list_decision_history(self, photo_hash: str) -> list[ReviewDecision]:
        """Return everything recorded for a photo, oldest first."""
        rows = self._all(
            "SELECT * FROM human_decisions WHERE photo_hash = ? ORDER BY id",
            photo_hash,
        )
        return [_review_decision(row) for row in rows]

    def list_training_decisions(self) -> list[ReviewDecision]:
        """Return the decisions that may be learned from: human ones only.

        Culls with the reason `DUPLICATE` are included, for the within-burst
        ranker. Leave them out when training the quality model.
        """
        rows = self._all(
            "SELECT * FROM current_decisions WHERE source = 'human' ORDER BY id"
        )
        return [_review_decision(row) for row in rows]

    # Metric corrections

    def add_metric_correction(
        self,
        photo_hash: str,
        run_id: int,
        metric_name: str,
        score: float,
        *,
        metric_version: str,
    ) -> None:
        """Record a person's score for a metric, next to the machine's own."""
        self._add_correction(photo_hash, run_id, metric_name, score, metric_version)

    def clear_metric_correction(
        self, photo_hash: str, run_id: int, metric_name: str
    ) -> None:
        """Undo a correction, so the machine's score applies again."""
        self._add_correction(photo_hash, run_id, metric_name, None, None)

    def _add_correction(
        self,
        photo_hash: str,
        run_id: int,
        metric_name: str,
        score: float | None,
        metric_version: str | None,
    ) -> None:
        self._db.execute(
            "INSERT INTO metric_corrections (photo_hash, run_id, metric_name, "
            "score, metric_version, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (photo_hash, run_id, metric_name, score, metric_version, _now()),
        )

    def list_metric_corrections(self, photo_hash: str) -> list[Correction]:
        """Return the corrections that apply to a photo, one per metric at most."""
        rows = self._all(
            "SELECT * FROM metric_corrections WHERE score IS NOT NULL AND id IN ("
            "SELECT MAX(id) FROM metric_corrections WHERE photo_hash = ? "
            "GROUP BY metric_name) ORDER BY metric_name",
            photo_hash,
        )
        return [
            Correction(
                metric_name=row["metric_name"],
                score=row["score"],
                metric_version=row["metric_version"],
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]

    # Player tags

    def add_player_tag(self, photo_hash: str, player_name: str) -> None:
        self._db.execute(
            "INSERT INTO player_tags (photo_hash, player_name, created_at) "
            "VALUES (?, ?, ?) ON CONFLICT (photo_hash, player_name) DO NOTHING",
            (photo_hash, player_name, _now()),
        )

    def remove_player_tag(self, photo_hash: str, player_name: str) -> None:
        self._db.execute(
            "DELETE FROM player_tags WHERE photo_hash = ? AND player_name = ?",
            (photo_hash, player_name),
        )

    def list_player_tags(self, photo_hash: str) -> list[str]:
        rows = self._all(
            "SELECT player_name FROM player_tags WHERE photo_hash = ? "
            "ORDER BY player_name",
            photo_hash,
        )
        return [row["player_name"] for row in rows]

    def _one(self, sql: str, *parameters: Any) -> sqlite3.Row | None:
        return self._db.execute(sql, parameters).fetchone()

    def _all(self, sql: str, *parameters: Any) -> list[sqlite3.Row]:
        return self._db.execute(sql, parameters).fetchall()


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _path_text(path: Path | None) -> str | None:
    return None if path is None else str(path)


def _run(row: sqlite3.Row) -> Run:
    return Run(
        id=row["id"],
        game_folder=Path(row["game_folder"]),
        config=json.loads(row["config"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _photo(row: sqlite3.Row) -> Photo:
    jpg, nef, captured_at = row["jpg_path"], row["nef_path"], row["captured_at"]
    return Photo(
        content_hash=row["content_hash"],
        jpg_path=Path(jpg) if jpg else None,
        nef_path=Path(nef) if nef else None,
        captured_at=datetime.fromisoformat(captured_at) if captured_at else None,
    )


def _review_decision(row: sqlite3.Row) -> ReviewDecision:
    return ReviewDecision(
        photo_hash=row["photo_hash"],
        run_id=row["run_id"],
        decision=Decision(row["decision"]),
        source=Source(row["source"]),
        cull_reason=row["cull_reason"],
        rules_version=row["rules_version"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )
