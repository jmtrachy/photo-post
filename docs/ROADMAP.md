# photo-post roadmap

Recommended order of execution for the GitHub issues. Order is a dependency-respecting
sequence (earlier milestones first, then ticket number). Tickets in the same milestone whose dependencies
are all done can be worked in parallel.

Requirements and rationale: [`docs/requirements.md`](requirements.md).

## M0 · Foundation

Project skeleton, CI, settings, data store, CLI, open questions.

| # | Issue | Title | Depends on |
|---|---|---|---|
| 1 | #1 | Remove legacy code and create the Python project skeleton | – |
| 2 | #2 | CI: lint and test on every pull request | #1 |
| 3 | #3 | Settings and per-run configuration model | #1 |
| 4 | #4 | SQLite data store: schema v1 and migrations | #1 |
| 5 | #5 | CLI entry point: `photopost run <folder>` with run lifecycle | #3, #4 |
| 6 | #6 | Resolve remaining open requirement questions | – |

## M1 · v1 Analysis

Ingest, detection, metrics, reject checks, scoring.

| # | Issue | Title | Depends on |
|---|---|---|---|
| 7 | #7 | Ingest: scan folder, pair NEF+JPG, hash and register photos | #4, #5 |
| 8 | #8 | Extract EXIF metadata with exiftool | #7 |
| 9 | #9 | Spike: does the Z8 record the AF point in a readable form? | #8 |
| 10 | #10 | Preview cache: downscaled working images per photo | #7 |
| 11 | #11 | Setup questions at the start of a run | #3, #5 |
| 12 | #12 | Analysis pipeline framework | #4, #10 |
| 13 | #13 | Person and ball detection | #12 |
| 14 | #14 | Pose estimation per detected person | #13 |
| 15 | #15 | Image embeddings | #12 |
| 16 | #16 | Burst grouping | #8, #15 |
| 17 | #17 | Primary-subject selection | #13, #16 |
| 18 | #18 | Metric: subject sharpness | #17 |
| 19 | #19 | Reject check: focus landed in front of or behind the primary subject | #18 |
| 20 | #20 | Reject check: subject blocked by a near-camera person | #17 |
| 21 | #21 | Metric: stride phase / muscle ripple (review signal) | #14, #17 |
| 22 | #22 | Metric: exposure (flag only) | #12 |
| 23 | #23 | Total score and keep/cull recommendation (v1, hand-tuned) | #18, #19, #20, #21, #22 |
| 24 | #24 | Within-burst ranking (v1 heuristic) | #16, #23 |

## M2 · v1 Review UI

Local review app, keyboard flow, filmstrip, learning mode, team profiles.

| # | Issue | Title | Depends on |
|---|---|---|---|
| 25 | #25 | Local review server and API | #4, #23 |
| 26 | #26 | Single-photo review view | #25 |
| 27 | #27 | Keyboard controls: agree-and-next, keep, cull, navigation | #26 |
| 28 | #28 | Burst filmstrip with "duplicate" culls | #24, #27 |
| 29 | #29 | Review state and resume | #27 |
| 30 | #30 | Visual overlays: subject box, pose, sharpness heat map, AF point | #26, #14, #18 |
| 31 | #31 | Learning mode: per-metric corrections | #27, #11 |
| 32 | #32 | Auto-decide band | #23, #29 |
| 33 | #33 | Grid view: filter by reason and bulk confirm | #26, #29 |
| 34 | #34 | Review order options (including least-confident first) | #29 |
| 35 | #35 | Spot-check auto decisions | #32, #33 |
| 36 | #36 | Team profiles: kits and roster | #4, #11 |
| 37 | #37 | Manual player tagging in the review UI | #27, #36 |

## M3 · v1 Commit

Copy keepers/culled, naming, manifests.

| # | Issue | Title | Depends on |
|---|---|---|---|
| 38 | #38 | Commit: copy keepers and culled files | #29 |
| 39 | #39 | Output naming rules | #37, #38 |
| 40 | #40 | Manifest in each output folder | #39 |

## M4 · Trust phase & evaluation

Replay evaluation, error reports, versioning.

| # | Issue | Title | Depends on |
|---|---|---|---|
| 41 | #41 | Replay evaluation harness | #23, #29 |
| 42 | #42 | Error report: biggest disagreements | #41 |
| 43 | #43 | Versioning and rollback for rules and learned models | #23 |

## M5 · Learning

Calibration, decision layer, burst ranker, taste model, retrain.

| # | Issue | Title | Depends on |
|---|---|---|---|
| 44 | #44 | Learn metric calibration from learning-mode corrections | #31, #41, #43 |
| 45 | #45 | Learn the decision layer from keep/cull decisions | #41, #43 |
| 46 | #46 | Learn the within-burst ranker from duplicate culls | #28, #41, #43 |
| 47 | #47 | Taste model on image embeddings | #15, #45 |
| 48 | #48 | Retrain command: candidate → evaluate → promote | #44, #45, #46 |

## M6 · v2 Team identification

Kit classification and team-based checks.

| # | Issue | Title | Depends on |
|---|---|---|---|
| 49 | #49 | Jersey kit classifier (field + keeper) | #14, #36 |
| 50 | #50 | Team as a signal: primary subject and "other team only" reject | #49, #17, #23 |
| 51 | #51 | Per-team kit learning from confirmed crops | #49, #48 |

## M7 · v3 Player identification

Numbers, faces, identity fusion, opt-out, purge.

| # | Issue | Title | Depends on |
|---|---|---|---|
| 52 | #52 | Jersey number recognition | #14, #36 |
| 53 | #53 | Face enrollment and matching (local only) | #14, #37, #36 |
| 54 | #54 | Identity fusion, burst propagation and confirm UI | #52, #53, #28 |
| 55 | #55 | Opt-out players: automatic flag/exclude | #54 |
| 56 | #56 | Purge face data per player or per season | #53 |

## Notes

- **v1 done** = M0–M4 complete, then the 4–5 game trust phase in learning mode (band 0/100).
- M5 (learning) only pays off once several games have been reviewed; the taste model (#47) needs roughly 5–10.
- `#37` (manual player tagging) and `#36` (team profiles) are in v1 because naming at commit needs them,
  and the tags become training data for v3 player identification.
