# photo-post tickets (source for issue creation)

Format: each ticket starts with `### Txx | Title`, followed by `milestone:`, `labels:`, `depends:` lines, then a body.
`Txx` references in bodies and `depends:` are rewritten to real `#issue` numbers on creation.
Requirement references (e.g. §2a) point to `docs/requirements.md`.

### T01 | Remove legacy code and create the Python project skeleton
milestone: M0
labels: area:foundation, type:chore, phase:v1
depends:

**Context:** The existing code in the repo is being replaced. Stack for v1 is Python (§7f).

**Scope**
- Remove `prep_photos.py` and other legacy files (keep a sensible `.gitignore`).
- Create a package layout (e.g. `src/photopost/`) with `pyproject.toml`, managed with `uv` (or equivalent).
- Add `ruff` (lint + format) and `pytest` with one passing placeholder test.
- Pin Python version (3.12+). Target platform: macOS on Apple Silicon.
- Update `README.md` with how to set up and run tests.

**Acceptance criteria**
- `uv sync && uv run pytest` passes on a clean checkout.
- `uv run ruff check` passes.
- No legacy code remains.

### T02 | CI: lint and test on every pull request
milestone: M0
labels: area:foundation, type:chore, phase:v1
depends: T01

**Scope**
- GitHub Actions workflow running `ruff check`, `ruff format --check` and `pytest` on PRs and pushes to `main`.
- Cache dependencies.
- Tests that need ML models or real photos are marked (e.g. `@pytest.mark.slow` / `@pytest.mark.photos`) and skipped in CI by default.

**Acceptance criteria**
- A PR shows a green check when lint and tests pass and a red one when they fail.

### T03 | Settings and per-run configuration model
milestone: M0
labels: area:foundation, type:feature, phase:v1
depends: T01

**Context:** Several behaviours are settings, not code: the auto-decide band (§8b-ii), team-shot cutoff (§3c), mode (§9a), kit colors (§3a).

**Scope**
- Global settings file (e.g. `~/.photopost/config.toml`) with defaults: auto-cull threshold `0`, auto-keep threshold `100`, team-shot cutoff `4`, data directory location.
- Per-run config object: game folder, team name, field kit color, keeper kit color, mode (`learning` | `get_it_done`), band thresholds.
- Typed models (pydantic or dataclasses) with validation.

**Acceptance criteria**
- Settings load with defaults when no file exists; overrides from file apply.
- Unit tests cover defaults, overrides and invalid values.

### T04 | SQLite data store: schema v1 and migrations
milestone: M0
labels: area:foundation, type:feature, phase:v1
depends: T01

**Context:** The database is the source of truth for analysis results and human decisions (§7c, §8d).

**Scope**
- Tables (initial): `runs` (game folder, config snapshot, timestamps), `photos` (content hash as identity, JPG path, NEF path, capture time), `exif`, `bursts`, `detections`, `metrics` (photo, metric name, raw value, score 0–100, pass/fail, producer version), `flags` (reject reasons + confidence), `machine_decisions`, `human_decisions` (decision, source `human`|`auto`, cull reason incl. `duplicate`, timestamp), `metric_corrections`, `player_tags`.
- Simple migration mechanism (version table + ordered migration scripts).
- Data access layer with tests.

**Acceptance criteria**
- Fresh DB is created and migrated automatically.
- Human decisions are stored separately from machine values; nothing in the schema lets re-analysis overwrite human decisions.
- Unit tests for create/read of each table.

### T05 | CLI entry point: `photopost run <folder>` with run lifecycle
milestone: M0
labels: area:foundation, type:feature, phase:v1
depends: T03, T04

**Context:** Workflow starts with "execute on folder XYZ" (§8a).

**Scope**
- CLI (e.g. `typer`) with `run <folder>` command.
- Creates a new run for a folder, or detects an existing run for that folder and offers to resume.
- Placeholder steps for: setup questions → ingest → analysis → open review UI.
- `photopost --version`.

**Acceptance criteria**
- Running twice on the same folder resumes the same run instead of creating a duplicate.
- Steps log clear progress to the terminal.

### T06 | Ingest: scan folder, pair NEF+JPG, hash and register photos
milestone: M1
labels: area:ingest, type:feature, phase:v1
depends: T04, T05

**Context:** The tool has both NEF and Fine JPEG for each shot and treats each pair as one photo (§1b). Filenames are not stable identities (§7c).

**Scope**
- Scan a folder for `.NEF`/`.JPG` (case-insensitive), pair by filename stem.
- Handle JPG-only and NEF-only photos.
- Compute a content hash (of the JPEG if present, else NEF) as the photo identity.
- Register photos in the DB; re-scanning is idempotent.

**Acceptance criteria**
- Tests with fixture files: pairs, orphans, mixed case extensions, re-scan does not duplicate.

### T07 | Extract EXIF metadata with exiftool
milestone: M1
labels: area:ingest, type:feature, phase:v1
depends: T06

**Scope**
- Use `exiftool` (batch mode, JSON output) to read: capture time **with sub-seconds**, shutter speed, aperture, ISO, focal length, camera model, image dimensions, orientation.
- Store in the `exif` table.
- Check for `exiftool` on startup with a clear install hint (`brew install exiftool`).

**Acceptance criteria**
- Sub-second timestamps are stored (needed for burst grouping at 20+ fps).
- A full game (~1,500 photos) extracts in under a minute.

### T08 | Spike: does the Z8 record the AF point in a readable form?
milestone: M1
labels: area:ingest, type:spike, phase:v1
depends: T07

**Context:** If the AF point is available, focus checks can measure sharpness where the camera was focusing (§1a, §2a).

**Scope**
- Using real Z8 NEF/JPEG files, check what `exiftool -a -G1 -s` exposes for AF area/point (e.g. AF area position, subject detection).
- Check whether the value maps reliably to image coordinates.
- Write up findings in `docs/spikes/af-point.md`.

**Acceptance criteria**
- Clear yes/no on availability, with the field names and a coordinate mapping if yes.
- If yes, a follow-up note on how T14/T18 should use it.

### T09 | Preview cache: downscaled working images per photo
milestone: M1
labels: area:ingest, type:feature, phase:v1
depends: T06

**Context:** Analysis reads JPEGs, not RAW (§1b open decision). A per-game cache avoids re-reading 50GB (§1c).

**Scope**
- Generate a downscaled preview (e.g. long edge 2048px) from the JPEG; fall back to the NEF's embedded full-size preview when no JPEG exists.
- Respect EXIF orientation.
- Store under the data directory, keyed by content hash.
- Parallelized; skips existing cache entries.

**Acceptance criteria**
- Cache for a full game builds in a reasonable time (target: a few minutes) and is reused on re-run.

### T10 | Setup questions at the start of a run
milestone: M1
labels: area:foundation, type:feature, phase:v1
depends: T03, T05

**Context:** The app asks about the game before analysis (§3a, §8a).

**Scope**
- Interactive prompts: team name, field kit color, keeper kit color, opponent kit color (§3b), mode (learning / get it done), auto-cull and auto-keep thresholds.
- Pre-fill answers from the last run.
- Learning mode forces the band to 0/100 (§9a).
- Save answers to the run's config snapshot.

**Acceptance criteria**
- Pressing enter through all prompts reuses last run's answers.
- Answers are stored with the run and visible on resume.

### T11 | Analysis pipeline framework
milestone: M1
labels: area:analysis, type:feature, phase:v1
depends: T04, T09

**Context:** All checks/metrics share one structure so they can be versioned, cached and later calibrated (§7a, §7b, §9c).

**Scope**
- A `Check`/`Metric` interface producing: raw value, score 0–100, pass/fail line, optional reject flag + confidence, producer name + version.
- Runner that executes checks over all photos in a run, in dependency order, with progress output.
- Results cached per (photo, check, version): re-runs skip unchanged work; a version bump recomputes.
- Uses Apple Silicon GPU (`mps`) where available, CPU fallback.

**Acceptance criteria**
- A trivial example metric runs over a run end to end and stores results.
- Re-running is near-instant when nothing changed.

### T12 | Person and ball detection
milestone: M1
labels: area:analysis, type:feature, phase:v1
depends: T11

**Scope**
- Run a YOLO detection model on previews; store person and sports-ball boxes with confidence.
- Choose a model size that balances speed/accuracy on Apple Silicon; document the choice.

**Acceptance criteria**
- Detections stored for every photo; a full game processes in a few minutes on the target Mac.
- Spot-checked visually on a sample of real game photos (see T29 overlays, or a debug image dump).

### T13 | Pose estimation per detected person
milestone: M1
labels: area:analysis, type:feature, phase:v1
depends: T12

**Context:** Pose is needed for stride phase (§2a muscle ripple) and later for torso crops (team kits, numbers).

**Scope**
- Run a pose model (e.g. YOLO-pose) and store keypoints per person, matched to detections.

**Acceptance criteria**
- Keypoints stored; low-confidence keypoints are marked as such.

### T14 | Primary-subject selection
milestone: M1
labels: area:analysis, type:feature, phase:v1
depends: T12, T15

**Context:** Several checks depend on knowing who the intended subject is (§2a "focus missed the primary subject").

**Scope**
- Heuristic scoring per person: size in frame, distance from centre, proximity to the ball, consistency across the burst (the player tracked through the sequence), and the AF point if T08 says it's available.
- Store the chosen primary subject and a confidence.
- Team membership will be added as a signal in v2 (T49).

**Acceptance criteria**
- On a hand-labelled sample of ~100 photos, the chosen subject matches the photographer's intended subject in most cases; results documented.

### T15 | Burst grouping
milestone: M1
labels: area:analysis, type:feature, phase:v1
depends: T07, T16

**Context:** Z8 bursts are dense (20+ fps); bursts drive the filmstrip and the within-burst ranker (§2b, §8c).

**Scope**
- Group photos into bursts using capture-time gaps (configurable, start ~0.5–1s) confirmed by embedding similarity (split when the scene changes).
- Store burst ID and position.

**Acceptance criteria**
- On a real game, bursts look right on visual inspection; thresholds documented.

### T16 | Image embeddings
milestone: M1
labels: area:analysis, type:feature, phase:v1
depends: T11

**Context:** Used for burst grouping now and for learned models later (§9c layer 3).

**Scope**
- Compute a general-purpose image embedding (e.g. CLIP or DINOv2) per preview, cached by content hash.
- Record the model name/version with the embeddings.

**Acceptance criteria**
- Embeddings computed for a full game and reused on re-run.

### T17 | Metric: subject sharpness
milestone: M1
labels: area:analysis, type:feature, phase:v1
depends: T14

**Scope**
- Measure sharpness on the primary subject's crop (not the whole frame), e.g. variance of Laplacian or a gradient-based measure, normalized for crop size.
- Also measure sharpness of other people and background regions (needed by T18).
- Score 0–100 with an initial hand-set mapping (calibration comes in T42).

**Acceptance criteria**
- Clearly sharp vs clearly soft subjects separate on a labelled sample.

### T18 | Reject check: focus landed in front of or behind the primary subject
milestone: M1
labels: area:analysis, type:feature, phase:v1
depends: T17

**Context:** Always a reject (§2a). With f/2.8 at 200mm the sharpness difference is usually obvious.

**Scope**
- Flag `focus_elsewhere` when another person or the background is clearly sharper than the primary subject.
- Includes the case where focus is on a player/ref crossing in front of the camera (`focus_on_blocker`).
- Conservative threshold: precision over recall (§2c).

**Acceptance criteria**
- On a labelled sample, flagged photos are nearly all true misses (target: no false rejects of keepers).

### T19 | Reject check: subject blocked by a near-camera person
milestone: M1
labels: area:analysis, type:feature, phase:v1
depends: T14

**Context:** Rejected in v1 even if the subject is sharp, but must be a **separate label** so a future "crop candidate" exception is a config change (§2a decision).

**Scope**
- Detect a large, close (and typically out-of-focus) person overlapping the frame or the primary subject.
- Flag `subject_blocked` (distinct from `focus_on_blocker` in T18), with overlap fraction stored.
- Config option (default: reject) to route these to a future "crop candidate" bucket instead.

**Acceptance criteria**
- Labels are distinct in the DB; config switch is covered by a test.

### T20 | Metric: stride phase / muscle ripple (review signal)
milestone: M1
labels: area:analysis, type:feature, phase:v1
depends: T13, T14

**Context:** Leg muscles rippling at foot strike look bad (§2a). Not a blur defect; treated as a timing problem. Expected to be one of the less reliable checks.

**Scope**
- From pose keypoints, estimate stride phase for the primary subject (foot planted under load vs mid-stride/airborne).
- Produce a 0–100 metric; use it in within-burst ranking and as a **review flag**, not an automatic reject.

**Acceptance criteria**
- On a sample of bursts, frames at foot strike score lower than mid-stride frames in most cases; limitations documented.

### T21 | Metric: exposure (flag only)
milestone: M1
labels: area:analysis, type:feature, phase:v1
depends: T11

**Context:** A dark JPEG may be recoverable from RAW, so exposure alone never triggers an automatic reject (§1b caveat).

**Scope**
- Histogram-based exposure metric (under/over, clipped highlights) on the JPEG.
- Flag for review only; never contributes a hard reject.

**Acceptance criteria**
- Metric stored; a test asserts exposure cannot produce a reject on its own.

### T22 | Total score and keep/cull recommendation (v1, hand-tuned)
milestone: M1
labels: area:analysis, type:feature, phase:v1
depends: T17, T18, T19, T20, T21

**Context:** Total score is derived only from metric scores and is never user-editable (§9b). v1 is judged on reject precision (§2c).

**Scope**
- Combine metric scores into a 0–100 total with hand-set weights stored in a versioned config.
- Hard reject flags cap the score low. The rules config lists which reasons are hard rejects; every other flag is a review flag and never rejects a photo on its own (§2a).
- Recommendation: keep / cull, with the list of reasons.
- Record the rules version on every result (§7b).

**Acceptance criteria**
- Every photo has a total, a recommendation and reasons after analysis.
- Changing weights bumps the version and recomputes only the decision layer.

### T23 | Within-burst ranking (v1 heuristic)
milestone: M1
labels: area:analysis, type:feature, phase:v1
depends: T15, T22

**Scope**
- Rank frames within each burst using the metric scores (sharpness, stride phase, subject size, etc.).
- Store rank and a "near-duplicate of best frame" similarity score (enables a future top-N cap, §2b).
- All frames remain eligible; no cap in v1.

**Acceptance criteria**
- Each burst has a stored ranking; best frame first.

### T24 | Local review server and API
milestone: M2
labels: area:ui, type:feature, phase:v1
depends: T04, T22

**Context:** Review UI is a local web app on localhost; nothing leaves the Mac (§1c, §7d).

**Scope**
- FastAPI (or similar) server bound to localhost, started by `photopost run` after analysis.
- Endpoints: run summary, review queue, photo detail (metrics, flags, recommendation, burst), serve previews, submit decisions.
- Opens the browser automatically.

**Acceptance criteria**
- API covered by tests; server only listens on 127.0.0.1.
- A ~1,500-photo game is ready for review within 30 minutes of the setup questions being answered, and the time each step took is logged (§4d).

### T25 | Single-photo review view
milestone: M2
labels: area:ui, type:feature, phase:v1
depends: T24

**Scope**
- Large photo with a side panel: total score, per-metric scores as 0–100 bars with a visible pass/fail line and color, keep/cull recommendation, reject reasons, and review flags shown separately (§2a).
- Proposed output name shown (§3c) once naming exists (T37).

**Acceptance criteria**
- All metric values and reasons for a photo are visible without scrolling on a typical laptop screen.

### T26 | Keyboard controls: agree-and-next, keep, cull, navigation
milestone: M2
labels: area:ui, type:feature, phase:v1
depends: T25

**Context:** "Agree" is one keystroke that accepts the recommendation and moves on; no score adjustment needed (§8c).

**Scope**
- Keys for: agree + next, keep, cull, next/previous, jump to next unreviewed.
- On-screen key legend.
- Each action saves immediately.

**Acceptance criteria**
- A photo can be reviewed with a single keystroke; decisions persist across reloads.

### T27 | Burst filmstrip with "duplicate" culls
milestone: M2
labels: area:ui, type:feature, phase:v1
depends: T23, T26

**Context:** Replaces flipping between files. Duplicate culls train the burst ranker, not the quality model (§8c).

**Scope**
- Filmstrip of the current photo's burst, best frame first, with each frame's score and decision state.
- Select frames in the strip and cull them with reason `duplicate`.
- Navigate the burst from the strip.

**Acceptance criteria**
- `duplicate` is stored as a distinct cull reason.

### T28 | Review state and resume
milestone: M2
labels: area:ui, type:feature, phase:v1
depends: T26

**Context:** A photo is reviewed once it has an approved decision; agreeing makes the machine values the approved ones (§8d).

**Scope**
- Progress indicator (reviewed / remaining, by bucket).
- On reopen, start at the first unreviewed photo.
- Machine-proposed and human-approved values both stored.

**Acceptance criteria**
- Quitting mid-review and running `photopost run` on the same folder resumes at the right photo.

### T29 | Visual overlays: subject box, pose, sharpness heat map, AF point
milestone: M2
labels: area:ui, type:feature, phase:v1
depends: T25, T13, T17

**Context:** Overlays are what make the trust phase fast: you can see *why* (§7d).

**Scope**
- Toggleable overlays: primary-subject box, other detections, pose skeleton, sharpness heat map, AF point (if T08 found it).

**Acceptance criteria**
- Each overlay toggles with a key; overlays align correctly with the image at any zoom.

### T30 | Learning mode: per-metric corrections
milestone: M2
labels: area:ui, area:learning, type:feature, phase:v1
depends: T26, T10

**Context:** In learning mode, agree = agree with decision and scores; adjusting any score clears the recommendation and requires an explicit keep/cull (§9b).

**Scope**
- Adjust individual metric scores from the keyboard.
- Adjusting clears the recommendation and prompts for keep/cull.
- Store corrections alongside machine values, and record whether the explicit decision matches what the adjusted scores imply (perception vs judgment error).
- Total score is recomputed, never edited directly.

**Acceptance criteria**
- Corrections and the error-type tag are stored; get-it-done mode does not show the adjustment controls.

### T31 | Auto-decide band
milestone: M2
labels: area:ui, area:analysis, type:feature, phase:v1
depends: T22, T28

**Context:** Below auto-cull → culled without review; above auto-keep → kept without review; start at 0/100 (§8b-ii).

**Scope**
- Apply the run's band after analysis; record those decisions with source `auto`.
- Review queue contains only photos in the band.
- Auto decisions are excluded from any training data export.

**Acceptance criteria**
- With 0/100 nothing is auto-decided; with 10/90 the queue shrinks accordingly; auto decisions are tagged.

### T32 | Grid view: filter by reason and bulk confirm
milestone: M2
labels: area:ui, type:feature, phase:v1
depends: T25, T28

**Context:** Reviewing every photo one at a time doesn't save time long term (§8c notes).

**Scope**
- Grid of thumbnails filtered by recommendation and/or reject reason or review flag (e.g. all `focus_elsewhere`).
- Multi-select, bulk confirm, quick override of single items.

**Acceptance criteria**
- 100+ flagged photos can be confirmed in under a minute.

### T33 | Review order options (including least-confident first)
milestone: M2
labels: area:ui, type:feature, phase:v1
depends: T28

**Scope**
- Order options: capture time, score descending, least confident first (closest to the keep/cull threshold).

**Acceptance criteria**
- Order is selectable and remembered between sessions.

### T34 | Spot-check auto decisions
milestone: M2
labels: area:ui, type:feature, phase:v1
depends: T31, T32

**Context:** Needed to check the band is safe to tighten (§8b-ii).

**Scope**
- Show a random sample (configurable size) of auto-culled and auto-kept photos for confirmation.
- Report agreement rate.

**Acceptance criteria**
- Spot-check results are stored and reported per run.

### T35 | Manual player tagging in the review UI
milestone: M2
labels: area:ui, type:feature, phase:v1
depends: T26, T47

**Context:** Player identification is v3, but v1 still needs names for renaming at commit (§8e). Manual tags also become training labels for T51–T53.

**Scope**
- Quick-pick from the team roster (keyboard: type to filter) to tag one or more players on a photo, or mark it as a team shot.
- Tags apply to the whole burst by default, with per-frame override.

**Acceptance criteria**
- Tags persist and appear in the proposed name.

### T36 | Commit: copy keepers and culled files
milestone: M3
labels: area:commit, type:feature, phase:v1
depends: T28

**Context:** Never deletes; copies into `keepers/` and `culled/` (§4b, §8e). `culled/` preserves rejects for training (§5a).

**Scope**
- Commit only when every photo has a decision (or with an explicit `--partial` flag).
- Copy JPG **and** NEF together.
- Use APFS clone copies when source and destination are on the same volume; real copies otherwise.
- Idempotent: re-commit after changes updates outputs without duplicate files.

**Acceptance criteria**
- Originals are untouched (verified by hash).
- Re-running commit produces no duplicates.

### T37 | Output naming rules
milestone: M3
labels: area:commit, type:feature, phase:v1
depends: T35, T36

**Context:** §3c naming decisions.

**Scope**
- One player → `name_xx`; 2–3 players → one copy per player; at or above the team-shot cutoff (default 4) → `team_xx`.
- `xx` is a per-name sequence within the game, zero-padded to two digits (three only past 99), ordered by capture time.
- NEF copy gets the matching name.
- Untagged keepers keep their original name (or a configurable fallback).

**Acceptance criteria**
- Unit tests for single, multi-player, team and untagged cases.

### T38 | Manifest in each output folder
milestone: M3
labels: area:commit, type:feature, phase:v1
depends: T37

**Scope**
- Write `manifest.json` (and optionally CSV) into `keepers/` and `culled/`: new name, original name, content hash, scores, decision, decision source, reasons, players, rules version.

**Acceptance criteria**
- Every output file appears in the manifest and can be traced back to its original.

### T39 | Replay evaluation harness
milestone: M4
labels: area:eval, type:feature, phase:v1
depends: T22, T28

**Context:** The trust phase measures accuracy by replaying games already reviewed (§2c, §6a, §9c).

**Scope**
- Command: `photopost eval <run(s)>` re-runs the current analysis against human decisions.
- Metrics: reject precision (how many machine rejects were human keepers), keep recall, per-metric agreement with learning-mode corrections.
- Excludes `auto` decisions from ground truth.

**Acceptance criteria**
- Produces a short report per run and an aggregate across runs.

### T40 | Error report: biggest disagreements
milestone: M4
labels: area:eval, type:feature, phase:v1
depends: T39

**Context:** Input for deliberate code changes (§9c layer 5).

**Scope**
- Report listing the photos where the machine and human disagreed most, grouped by metric/reason, with thumbnails (HTML report or a view in the review UI).

**Acceptance criteria**
- Report can be generated for any reviewed run.

### T41 | Versioning and rollback for rules and learned models
milestone: M4
labels: area:eval, area:learning, type:feature, phase:v1
depends: T22

**Scope**
- Version registry for decision rules, calibrations and learned heads.
- Every stored result references the version that produced it.
- `photopost versions list` / `use <version>` to roll back.

**Acceptance criteria**
- Rolling back changes which version future analysis uses without touching human decisions.

### T42 | Learn metric calibration from learning-mode corrections
milestone: M5
labels: area:learning, type:feature, phase:learning
depends: T30, T39, T41

**Context:** Makes "focus 70" mean what James means by 70 (§9c layer 2).

**Scope**
- Fit a calibration curve (e.g. isotonic regression) per metric from raw values vs human-corrected scores.
- Only human-reviewed data; never `auto` decisions.

**Acceptance criteria**
- Calibrated metrics agree with human scores better than uncalibrated on held-out runs (via T39).

### T43 | Learn the decision layer from keep/cull decisions
milestone: M5
labels: area:learning, type:feature, phase:learning
depends: T39, T41

**Context:** Fixes judgment errors: metrics right, combined wrong (§9b, §9c layer 4). Uses get-it-done decisions too (§9a).

**Scope**
- Learn weights/thresholds mapping metric scores to keep/cull (e.g. logistic regression) with a reject-precision constraint.
- Excludes `duplicate` culls and `auto` decisions.

**Acceptance criteria**
- Beats the hand-tuned v1 rules on held-out runs without lowering reject precision.

### T44 | Learn the within-burst ranker from duplicate culls
milestone: M5
labels: area:learning, type:feature, phase:learning
depends: T27, T39, T41

**Scope**
- Pairwise ranker (e.g. LightGBM ranker or logistic regression on feature differences) trained on kept-vs-duplicate pairs within bursts.

**Acceptance criteria**
- Picks the human-kept frame as best in more bursts than the v1 heuristic on held-out runs.

### T45 | Taste model on image embeddings
milestone: M5
labels: area:learning, type:feature, phase:learning
depends: T16, T43

**Context:** Captures "just not a good photo" (§9c layer 3). Needs roughly 5–10 fully reviewed games before it's trustworthy.

**Scope**
- Lightweight classifier on frozen embeddings plus metric scores predicting keep vs cull.
- Fed into the decision layer as an additional metric; can be disabled.

**Acceptance criteria**
- Reports when there isn't enough data and stays disabled until a minimum is met.

### T46 | Retrain command: candidate → evaluate → promote
milestone: M5
labels: area:learning, type:feature, phase:learning
depends: T42, T43, T44

**Context:** Retraining is on demand, never silently in the background (§9c).

**Scope**
- `photopost retrain` trains all learned layers into a candidate version, evaluates it with T39 on held-out runs, and promotes it only if it beats the current version.
- Prints a comparison summary.

**Acceptance criteria**
- A worse candidate is never promoted; promotion and rollback are logged.

### T47 | Team profiles: kits and roster
milestone: M2
labels: area:team-id, type:feature, phase:v1
depends: T04, T10

**Context:** Saved teams (e.g. "MTA U16 Girls") with their kit colors and roster (§3a, §3c). The roster is needed in v1 for manual tagging (T35).

**Scope**
- Store teams with: name, field kits, keeper kits, roster (name, jersey number, opted-out flag).
- CLI/UI to create and edit a team; setup questions (T10) offer saved teams and their kits.

**Acceptance criteria**
- Selecting a saved team in setup pre-fills kit choices and loads the roster.

### T48 | Jersey kit classifier (field + keeper)
milestone: M6
labels: area:team-id, type:feature, phase:v2
depends: T13, T47

**Context:** The keeper wears a different kit; the opponent keeper must not be mistaken for ours (§3a).

**Scope**
- Torso crop from pose keypoints; classify kit as ours-field, ours-keeper, opponent, unknown.
- Start with color matching against the run's kit colors, including the opponent's (§3b); leave a hook for a learned classifier (T50).

**Acceptance criteria**
- On a labelled sample, our players (incl. keeper) are identified with high precision.

### T49 | Team as a signal: primary subject and "other team only" reject
milestone: M6
labels: area:team-id, type:feature, phase:v2
depends: T48, T14, T22

**Scope**
- Add team membership as a signal in primary-subject selection and in scoring (§2d).
- New check `opponent_only`: no one in the photo is on our team, field or keeper, and the players are on the other team (§2a). A player whose kit is unknown may be ours, so it prevents the reject.
- Conservative threshold.

**Acceptance criteria**
- Measured with T39 on reviewed runs; no drop in reject precision.

### T50 | Per-team kit learning from confirmed crops
milestone: M6
labels: area:team-id, area:learning, type:feature, phase:v2
depends: T48, T46

**Scope**
- Collect torso crops confirmed through review/tagging; train a small per-team kit classifier that improves over the season.

**Acceptance criteria**
- Learned classifier beats pure color matching on held-out runs for that team.

### T51 | Jersey number recognition
milestone: M7
labels: area:player-id, type:feature, phase:v3
depends: T13, T47

**Scope**
- Detect and read jersey numbers on player crops (evaluate Apple Vision text recognition vs PaddleOCR; document the choice).
- Map numbers to roster names; store with confidence.

**Acceptance criteria**
- Reports read rate and accuracy on a labelled sample (manual tags from T35 are the ground truth).

### T52 | Face enrollment and matching (local only)
milestone: M7
labels: area:player-id, type:feature, phase:v3
depends: T13, T35, T47

**Scope**
- Enroll players from confirmed tags (T35); compute and store face embeddings locally.
- Match faces in new photos to enrolled players with confidence.

**Acceptance criteria**
- Accuracy reported on held-out tagged photos; all face data stays on the Mac.

### T53 | Identity fusion, burst propagation and confirm UI
milestone: M7
labels: area:player-id, area:ui, type:feature, phase:v3
depends: T51, T52, T27

**Context:** Number and face each fail often; combined, plus propagation across a burst, they cover much more (§3c).

**Scope**
- Combine number, face and burst context into a player identity with confidence.
- Propose names automatically; low-confidence identities get a quick confirm step in the review UI.
- Confirmations feed back as new enrollment data.

**Acceptance criteria**
- Proposed names are correct for most keepers on a reviewed run; confirmations are stored.

### T54 | Opt-out players: automatic flag/exclude
milestone: M7
labels: area:player-id, type:feature, phase:v3
depends: T53

**Context:** Families can opt their kids out (§3c).

**Scope**
- Any photo where an opted-out player is identified is flagged and excluded from keepers by default, with a visible reason.

**Acceptance criteria**
- Opted-out players never appear in committed keepers without an explicit human override.

### T55 | Purge face data per player or per season
milestone: M7
labels: area:player-id, type:feature, phase:v3
depends: T52

**Context:** Face embeddings persist after photos are deleted (§3c note).

**Scope**
- Commands to delete all face/identity data for one player or for a whole team/season.

**Acceptance criteria**
- After purge, no embeddings or enrollments remain for the target (verified by test).

### T56 | Resolve remaining open requirement questions
milestone: M0
labels: type:tracking
depends:

**Context:** Tracking issue for questions still open in `docs/requirements.md`. Answers update the doc and, where needed, create new tickets.

**Open items**
- [ ] §1c: internal disk or external drive?
- [ ] §2a: remaining hard rejects (subject cropped, back of head only, other team only, exposure) and exceptions
- [ ] §2d: favor team generally, specific players, or everyone equally?
- [ ] §3b: are opponent colors known ahead of time?
- [ ] §3c: confirm team-shot cutoff (default 4) and that `xx` is a sequence number
- [ ] §4d: acceptable runtime per game
- [ ] §5b: number of past games that could be relabelled
- [ ] §5c: retraining trigger (proposed: on demand)
- [ ] §6a / §6b: success criteria and definition of done for v1
- [ ] §8c-i: metrics as 0–100 vs booleans (lean: continuous with pass/fail line)

### T57 | Review flags: subject cropped, back of head only, motion blur
milestone: M1
labels: area:analysis, type:feature, phase:v1
depends: T13, T14, T17, T22

**Context:** These three problems are flagged for review and never reject a photo on their own (§2a).

**Scope**
- `subject_cropped`: an important part of the primary subject is cut off by the edge of the frame.
- `back_of_head`: the primary subject faces away and no face is visible.
- `motion_blur`: the primary subject is blurred by movement rather than by missed focus.
- Each is stored as its own flag with a confidence, and isn't in the list of hard rejects in T22.

**Acceptance criteria**
- The three flags are distinct in the DB.
- A test asserts that none of them can produce a reject on its own.
- Spot-checked on a sample of real photos; limitations documented.
