"""Run checks over a run's photos and store what they find.

To add a check, subclass `Check` and list it in `checks.py`.
"""

import hashlib
import sqlite3
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter
from itertools import batched
from pathlib import Path
from types import MappingProxyType

from photopost.models import ModelError
from photopost.previews import preview_path
from photopost.store import Detection, Metric, Photo, Run, Store
from photopost.terminal import count_photos, say, shortened

PROGRESS_INTERVAL = 250  # photos

# What image and model libraries raise for a photo they can't handle. Anything else
# is a bug in the check, so it isn't caught.
PHOTO_ERRORS = (OSError, ValueError, RuntimeError)


@dataclass(frozen=True, kw_only=True)
class Measurement:
    """One metric of one photo: what was measured, and its score from 0 to 100."""

    raw_value: float
    score: float


@dataclass(frozen=True, kw_only=True)
class Findings:
    """What one check found in one photo."""

    metrics: Mapping[str, Measurement] = field(default_factory=dict)
    flags: Mapping[str, float] = field(default_factory=dict)  # reason to confidence
    detections: Sequence[Detection] = ()


@dataclass(frozen=True, kw_only=True)
class CheckInput:
    """One photo to check.

    `preview` is upright and is what checks normally read. A check that needs finer
    detail can read the photo's own files, but must never change them.
    """

    photo: Photo
    preview: Path
    found: Mapping[str, Findings]  # by the name of each check in `needs`


class Check(ABC):
    """One step of the analysis.

    Results are kept for as long as the version stays the same, so raise it after
    any change that could affect them, including to the pass lines. Checks that
    need this one are then redone too.
    """

    name: str
    version: str
    needs: Sequence[str] = ()  # names of the checks whose findings it uses
    # Its metrics, and the score each needs to pass.
    pass_lines: Mapping[str, float] = MappingProxyType({})
    review_reasons: frozenset[str] = frozenset()  # flags that only ask for a look
    reject_reasons: frozenset[str] = frozenset()  # flags that may reject a photo
    batch_size: int = 16

    def prepare(self, data_dir: Path) -> None:
        """Load what the check needs, such as a model. Called before `run`.

        It's only called if there are photos to check, so this can be slow. Raise
        `ModelError` to skip the check, and those that need it, until the next run.
        """

    @abstractmethod
    def run(self, photos: Sequence[CheckInput]) -> Sequence[Findings]:
        """Return the findings for each photo, in the same order.

        Raise one of `PHOTO_ERRORS` if a photo can't be checked. The others in the
        batch are then checked without it, and it's tried again on the next run.
        """


def run_checks(store: Store, run: Run, checks: Sequence[Check]) -> None:
    """Run the checks on the photos each one hasn't finished yet."""
    checks = in_order(checks)
    versions = producer_versions(checks)
    photos = []
    without_preview = 0
    for photo in store.list_photos(run.id):
        if preview_path(store.data_dir, photo.content_hash).exists():
            photos.append(photo)
        else:
            without_preview += 1

    finished: dict[str, set[str]] = {}
    nothing_new = True
    for check in checks:
        done = store.list_finished(run.id, versions[check.name])
        finished[check.name] = done
        todo = [
            photo
            for photo in photos
            if photo.content_hash not in done
            # If a needed check failed on a photo, this one can't run on it.
            and all(photo.content_hash in finished[name] for name in check.needs)
        ]
        if todo:
            nothing_new = False
            try:
                check.prepare(store.data_dir)
            except ModelError as error:
                # Reviewing works without it. The next run tries again.
                say(f"Warning: skipped {check.name}. {error}")
                continue
            done |= _run_check(store, check, versions, todo)

    if nothing_new:
        say("Nothing new to analyze")
    if without_preview:
        say(f"Warning: {count_photos(without_preview)} without a preview, not analyzed")


def in_order(checks: Sequence[Check]) -> list[Check]:
    """Return the checks with each one after those it needs."""
    by_name = {check.name: check for check in checks}
    if len(by_name) < len(checks):
        raise ValueError("two checks have the same name")
    for kind in ("metric", "flag"):
        names = [name for check in checks for name in _declared(check, kind)]
        if len(set(names)) < len(names):
            raise ValueError(f"the same {kind} is declared twice")
    for check in checks:
        if missing := set(check.needs) - by_name.keys():
            raise ValueError(f"{check.name} needs unknown checks: {sorted(missing)}")
    graph = {check.name: check.needs for check in checks}
    try:
        return [by_name[name] for name in TopologicalSorter(graph).static_order()]
    except CycleError as error:
        raise ValueError(f"checks need each other: {error.args[1]}") from error


def producer_versions(checks: Sequence[Check]) -> dict[str, str]:
    """Return the version to store each check's results under, by check name.

    It includes the versions of the checks it needs, so that changing one of those
    makes this check's results out of date as well.
    """
    versions: dict[str, str] = {}
    for check in in_order(checks):
        version = f"{check.name} {check.version}"
        if check.needs:
            needed = "\n".join(sorted(versions[name] for name in check.needs))
            version += f" [{hashlib.sha256(needed.encode()).hexdigest()[:8]}]"
        versions[check.name] = version
    return versions


def _declared(check: Check, kind: str) -> list[str]:
    if kind == "metric":
        return list(check.pass_lines)
    return [*check.review_reasons, *check.reject_reasons]


def _run_check(
    store: Store, check: Check, versions: Mapping[str, str], photos: Sequence[Photo]
) -> set[str]:
    """Run one check, saving after every batch. Return the photos it finished."""
    finished = set()
    problems = []
    handled = 0
    for batch in batched(photos, check.batch_size):
        inputs = [_input(store, check, versions, photo) for photo in batch]
        results = _try_batch(check, inputs)
        with store.transaction():
            for photo, result in zip(batch, results, strict=True):
                if isinstance(result, Findings):
                    result = _save(store, check, versions[check.name], photo, result)
                if result is None:
                    finished.add(photo.content_hash)
                else:
                    name = (photo.jpg_path or photo.nef_path).name
                    problems.append(f"{name}: {type(result).__name__}: {result}")
        before, handled = handled, handled + len(batch)
        if before // PROGRESS_INTERVAL < handled // PROGRESS_INTERVAL and handled < len(
            photos
        ):
            say(f"{check.name}: {handled:,} of {count_photos(len(photos))}")

    say(f"{check.name}: {count_photos(len(finished))}")
    for problem in shortened(problems):
        say(f"Warning: {check.name} failed on {problem}")
    return finished


def _input(
    store: Store, check: Check, versions: Mapping[str, str], photo: Photo
) -> CheckInput:
    return CheckInput(
        photo=photo,
        preview=preview_path(store.data_dir, photo.content_hash),
        found={
            name: load_findings(store, photo.content_hash, versions[name])
            for name in check.needs
        },
    )


def _try_batch(
    check: Check, inputs: Sequence[CheckInput]
) -> Sequence[Findings | Exception]:
    """Return each photo's findings, or the error if it can't be checked."""
    try:
        results = check.run(inputs)
        if len(results) != len(inputs):
            raise ValueError(f"{len(results)} results for {len(inputs)} photos")
        for findings in results:
            _check_declared(check, findings)
    except PHOTO_ERRORS as error:
        if len(inputs) == 1:
            return [error]
        # One photo may have failed the whole batch, so find out which.
        return [_try_batch(check, [single])[0] for single in inputs]
    return results


def _check_declared(check: Check, findings: Findings) -> None:
    for kind, names in (("metric", findings.metrics), ("flag", findings.flags)):
        if unknown := names.keys() - set(_declared(check, kind)):
            raise ValueError(f"{kind} not declared: {sorted(unknown)}")


def _save(
    store: Store, check: Check, version: str, photo: Photo, findings: Findings
) -> Exception | None:
    """Save one photo's findings. Return the error if they aren't valid."""
    photo_hash = photo.content_hash
    try:
        with store.transaction():
            for name, measurement in findings.metrics.items():
                metric = Metric(
                    name=name,
                    producer_version=version,
                    raw_value=measurement.raw_value,
                    score=measurement.score,
                    passed=measurement.score >= check.pass_lines[name],
                )
                store.save_metric(photo_hash, metric)
            store.replace_flags(photo_hash, check.name, version, dict(findings.flags))
            store.replace_detections(photo_hash, version, findings.detections)
            store.mark_finished(photo_hash, version)
    except sqlite3.IntegrityError as error:  # such as a score over 100
        return error
    return None


def load_findings(store: Store, photo_hash: str, version: str) -> Findings:
    """Return what was stored for a photo under a version from `producer_versions`."""
    return Findings(
        metrics={
            metric.name: Measurement(raw_value=metric.raw_value, score=metric.score)
            for metric in store.list_metrics(photo_hash)
            if metric.producer_version == version
        },
        flags={
            flag.reason: flag.confidence
            for flag in store.list_flags(photo_hash)
            if flag.producer_version == version
        },
        detections=store.list_detections(photo_hash, version),
    )
