# photo-post roadmap

Recommended order of execution for the GitHub issues. Order is a dependency-respecting
sequence (earlier milestones first, then ticket number). Tickets in the same milestone whose dependencies
are all done can be worked in parallel. Completed issues are struck through.

Requirements and rationale: [`docs/requirements.md`](requirements.md).

## M0 · Foundation

Project skeleton, CI, settings, data store, CLI, open questions.

| # | Issue | Title | Depends on |
|---|---|---|---|
| 1 | [#1](https://github.com/jmtrachy/photo-post/issues/1) | ~~Remove legacy code and create the Python project skeleton~~ | – |
| 2 | [#2](https://github.com/jmtrachy/photo-post/issues/2) | ~~CI: lint and test on every pull request~~ | [#1](https://github.com/jmtrachy/photo-post/issues/1) |
| 3 | [#3](https://github.com/jmtrachy/photo-post/issues/3) | ~~Settings and per-run configuration model~~ | [#1](https://github.com/jmtrachy/photo-post/issues/1) |
| 4 | [#4](https://github.com/jmtrachy/photo-post/issues/4) | ~~SQLite data store: schema v1 and migrations~~ | [#1](https://github.com/jmtrachy/photo-post/issues/1) |
| 5 | [#5](https://github.com/jmtrachy/photo-post/issues/5) | ~~CLI entry point: `photopost run <folder>` with run lifecycle~~ | [#3](https://github.com/jmtrachy/photo-post/issues/3), [#4](https://github.com/jmtrachy/photo-post/issues/4) |
| 6 | [#6](https://github.com/jmtrachy/photo-post/issues/6) | ~~Resolve remaining open requirement questions~~ | – |

## M1 · v1 Analysis

Ingest, detection, metrics, reject checks, scoring.

The basic viewer comes before detection, so each new check can be judged by eye as it's built.

| # | Issue | Title | Depends on |
|---|---|---|---|
| 7 | [#7](https://github.com/jmtrachy/photo-post/issues/7) | ~~Ingest: scan folder, pair NEF+JPG, hash and register photos~~ | [#4](https://github.com/jmtrachy/photo-post/issues/4), [#5](https://github.com/jmtrachy/photo-post/issues/5) |
| 8 | [#8](https://github.com/jmtrachy/photo-post/issues/8) | ~~Extract EXIF metadata with exiftool~~ | [#7](https://github.com/jmtrachy/photo-post/issues/7) |
| 9 | [#9](https://github.com/jmtrachy/photo-post/issues/9) | ~~Spike: does the Z8 record the AF point in a readable form?~~ | [#8](https://github.com/jmtrachy/photo-post/issues/8) |
| 10 | [#10](https://github.com/jmtrachy/photo-post/issues/10) | ~~Preview cache: downscaled working images per photo~~ | [#7](https://github.com/jmtrachy/photo-post/issues/7) |
| 11 | [#11](https://github.com/jmtrachy/photo-post/issues/11) | ~~Setup questions at the start of a run~~ | [#3](https://github.com/jmtrachy/photo-post/issues/3), [#5](https://github.com/jmtrachy/photo-post/issues/5) |
| 12 | [#74](https://github.com/jmtrachy/photo-post/issues/74) | ~~Basic viewer: browse photos, keep and cull~~ | [#8](https://github.com/jmtrachy/photo-post/issues/8), [#10](https://github.com/jmtrachy/photo-post/issues/10) |
| 13 | [#12](https://github.com/jmtrachy/photo-post/issues/12) | ~~Analysis pipeline framework~~ | [#4](https://github.com/jmtrachy/photo-post/issues/4), [#10](https://github.com/jmtrachy/photo-post/issues/10) |
| 14 | [#13](https://github.com/jmtrachy/photo-post/issues/13) | ~~Person and ball detection~~ | [#12](https://github.com/jmtrachy/photo-post/issues/12) |
| 15 | [#14](https://github.com/jmtrachy/photo-post/issues/14) | Pose estimation per detected person | [#13](https://github.com/jmtrachy/photo-post/issues/13) |
| 16 | [#16](https://github.com/jmtrachy/photo-post/issues/16) | ~~Burst grouping~~ | [#8](https://github.com/jmtrachy/photo-post/issues/8) |
| 17 | [#17](https://github.com/jmtrachy/photo-post/issues/17) | Primary-subject selection | [#13](https://github.com/jmtrachy/photo-post/issues/13), [#16](https://github.com/jmtrachy/photo-post/issues/16) |
| 18 | [#18](https://github.com/jmtrachy/photo-post/issues/18) | Metric: subject sharpness | [#17](https://github.com/jmtrachy/photo-post/issues/17) |
| 19 | [#19](https://github.com/jmtrachy/photo-post/issues/19) | Reject check: focus landed in front of or behind the primary subject | [#18](https://github.com/jmtrachy/photo-post/issues/18) |
| 20 | [#20](https://github.com/jmtrachy/photo-post/issues/20) | Reject check: subject blocked by a near-camera person | [#17](https://github.com/jmtrachy/photo-post/issues/17) |
| 21 | [#21](https://github.com/jmtrachy/photo-post/issues/21) | Metric: stride phase / muscle ripple (review signal) | [#14](https://github.com/jmtrachy/photo-post/issues/14), [#17](https://github.com/jmtrachy/photo-post/issues/17) |
| 22 | [#22](https://github.com/jmtrachy/photo-post/issues/22) | ~~Metric: exposure (flag only)~~ | [#12](https://github.com/jmtrachy/photo-post/issues/12) |
| 23 | [#70](https://github.com/jmtrachy/photo-post/issues/70) | Metric: subject separation from the background (score only) | [#17](https://github.com/jmtrachy/photo-post/issues/17) |
| 24 | [#23](https://github.com/jmtrachy/photo-post/issues/23) | Total score and keep/cull recommendation (v1, hand-tuned) | [#18](https://github.com/jmtrachy/photo-post/issues/18), [#19](https://github.com/jmtrachy/photo-post/issues/19), [#20](https://github.com/jmtrachy/photo-post/issues/20), [#21](https://github.com/jmtrachy/photo-post/issues/21), [#22](https://github.com/jmtrachy/photo-post/issues/22), [#70](https://github.com/jmtrachy/photo-post/issues/70) |
| 25 | [#24](https://github.com/jmtrachy/photo-post/issues/24) | Within-burst ranking (v1 heuristic) | [#16](https://github.com/jmtrachy/photo-post/issues/16), [#23](https://github.com/jmtrachy/photo-post/issues/23) |
| 26 | [#65](https://github.com/jmtrachy/photo-post/issues/65) | Review flags: subject cropped, back of head only, motion blur | [#14](https://github.com/jmtrachy/photo-post/issues/14), [#17](https://github.com/jmtrachy/photo-post/issues/17), [#18](https://github.com/jmtrachy/photo-post/issues/18), [#23](https://github.com/jmtrachy/photo-post/issues/23) |

## M2 · v1 Review UI

Local review app, keyboard flow, filmstrip, learning mode, team profiles.

| # | Issue | Title | Depends on |
|---|---|---|---|
| 27 | [#25](https://github.com/jmtrachy/photo-post/issues/25) | Local review server and API | [#4](https://github.com/jmtrachy/photo-post/issues/4), [#23](https://github.com/jmtrachy/photo-post/issues/23), [#74](https://github.com/jmtrachy/photo-post/issues/74) |
| 28 | [#26](https://github.com/jmtrachy/photo-post/issues/26) | Single-photo review view | [#25](https://github.com/jmtrachy/photo-post/issues/25) |
| 29 | [#27](https://github.com/jmtrachy/photo-post/issues/27) | Keyboard controls: agree-and-next, keep, cull, navigation | [#26](https://github.com/jmtrachy/photo-post/issues/26) |
| 30 | [#28](https://github.com/jmtrachy/photo-post/issues/28) | Burst filmstrip with "duplicate" culls | [#24](https://github.com/jmtrachy/photo-post/issues/24), [#27](https://github.com/jmtrachy/photo-post/issues/27) |
| 31 | [#29](https://github.com/jmtrachy/photo-post/issues/29) | Review state and resume | [#27](https://github.com/jmtrachy/photo-post/issues/27) |
| 32 | [#30](https://github.com/jmtrachy/photo-post/issues/30) | Visual overlays: subject box, pose, sharpness heat map, AF point | [#26](https://github.com/jmtrachy/photo-post/issues/26), [#14](https://github.com/jmtrachy/photo-post/issues/14), [#18](https://github.com/jmtrachy/photo-post/issues/18) |
| 33 | [#31](https://github.com/jmtrachy/photo-post/issues/31) | Learning mode: per-metric corrections | [#27](https://github.com/jmtrachy/photo-post/issues/27), [#11](https://github.com/jmtrachy/photo-post/issues/11) |
| 34 | [#32](https://github.com/jmtrachy/photo-post/issues/32) | Auto-decide band | [#23](https://github.com/jmtrachy/photo-post/issues/23), [#29](https://github.com/jmtrachy/photo-post/issues/29) |
| 35 | [#33](https://github.com/jmtrachy/photo-post/issues/33) | Grid view: filter by reason and bulk confirm | [#26](https://github.com/jmtrachy/photo-post/issues/26), [#29](https://github.com/jmtrachy/photo-post/issues/29) |
| 36 | [#34](https://github.com/jmtrachy/photo-post/issues/34) | Review order options (including least-confident first) | [#29](https://github.com/jmtrachy/photo-post/issues/29) |
| 37 | [#35](https://github.com/jmtrachy/photo-post/issues/35) | Spot-check auto decisions | [#32](https://github.com/jmtrachy/photo-post/issues/32), [#33](https://github.com/jmtrachy/photo-post/issues/33) |
| 38 | [#36](https://github.com/jmtrachy/photo-post/issues/36) | Team profiles: kits and roster | [#4](https://github.com/jmtrachy/photo-post/issues/4), [#11](https://github.com/jmtrachy/photo-post/issues/11) |
| 39 | [#37](https://github.com/jmtrachy/photo-post/issues/37) | Manual player tagging in the review UI | [#27](https://github.com/jmtrachy/photo-post/issues/27), [#36](https://github.com/jmtrachy/photo-post/issues/36) |

## M3 · v1 Commit

Copy keepers/culled, naming, manifests.

| # | Issue | Title | Depends on |
|---|---|---|---|
| 40 | [#38](https://github.com/jmtrachy/photo-post/issues/38) | Commit: copy keepers and culled files | [#74](https://github.com/jmtrachy/photo-post/issues/74) |
| 41 | [#39](https://github.com/jmtrachy/photo-post/issues/39) | Output naming rules | [#37](https://github.com/jmtrachy/photo-post/issues/37), [#38](https://github.com/jmtrachy/photo-post/issues/38) |
| 42 | [#40](https://github.com/jmtrachy/photo-post/issues/40) | Manifest in each output folder | [#39](https://github.com/jmtrachy/photo-post/issues/39), [#23](https://github.com/jmtrachy/photo-post/issues/23) |

## M4 · Trust phase & evaluation

Replay evaluation, error reports, versioning.

| # | Issue | Title | Depends on |
|---|---|---|---|
| 43 | [#41](https://github.com/jmtrachy/photo-post/issues/41) | Replay evaluation harness | [#23](https://github.com/jmtrachy/photo-post/issues/23), [#29](https://github.com/jmtrachy/photo-post/issues/29), [#31](https://github.com/jmtrachy/photo-post/issues/31) |
| 44 | [#42](https://github.com/jmtrachy/photo-post/issues/42) | Error report: biggest disagreements | [#41](https://github.com/jmtrachy/photo-post/issues/41) |
| 45 | [#43](https://github.com/jmtrachy/photo-post/issues/43) | Versioning and rollback for rules and learned models | [#23](https://github.com/jmtrachy/photo-post/issues/23) |

## M5 · Learning

Calibration, decision layer, burst ranker, taste model, retrain.

| # | Issue | Title | Depends on |
|---|---|---|---|
| 46 | [#44](https://github.com/jmtrachy/photo-post/issues/44) | Learn metric calibration from learning-mode corrections | [#31](https://github.com/jmtrachy/photo-post/issues/31), [#41](https://github.com/jmtrachy/photo-post/issues/41), [#43](https://github.com/jmtrachy/photo-post/issues/43) |
| 47 | [#45](https://github.com/jmtrachy/photo-post/issues/45) | Learn the decision layer from keep/cull decisions | [#41](https://github.com/jmtrachy/photo-post/issues/41), [#43](https://github.com/jmtrachy/photo-post/issues/43) |
| 48 | [#46](https://github.com/jmtrachy/photo-post/issues/46) | Learn the within-burst ranker from duplicate culls | [#28](https://github.com/jmtrachy/photo-post/issues/28), [#41](https://github.com/jmtrachy/photo-post/issues/41), [#43](https://github.com/jmtrachy/photo-post/issues/43) |
| 49 | [#47](https://github.com/jmtrachy/photo-post/issues/47) | Taste model on image embeddings | [#15](https://github.com/jmtrachy/photo-post/issues/15), [#45](https://github.com/jmtrachy/photo-post/issues/45) |
| 50 | [#48](https://github.com/jmtrachy/photo-post/issues/48) | Retrain command: candidate → evaluate → promote | [#44](https://github.com/jmtrachy/photo-post/issues/44), [#45](https://github.com/jmtrachy/photo-post/issues/45), [#46](https://github.com/jmtrachy/photo-post/issues/46), [#47](https://github.com/jmtrachy/photo-post/issues/47) |

## M6 · v2 Team identification

Kit classification and team-based checks.

| # | Issue | Title | Depends on |
|---|---|---|---|
| 51 | [#49](https://github.com/jmtrachy/photo-post/issues/49) | Jersey kit classifier (field + keeper) | [#14](https://github.com/jmtrachy/photo-post/issues/14), [#36](https://github.com/jmtrachy/photo-post/issues/36) |
| 52 | [#50](https://github.com/jmtrachy/photo-post/issues/50) | Team as a signal: primary subject and "other team only" reject | [#49](https://github.com/jmtrachy/photo-post/issues/49), [#17](https://github.com/jmtrachy/photo-post/issues/17), [#23](https://github.com/jmtrachy/photo-post/issues/23), [#41](https://github.com/jmtrachy/photo-post/issues/41) |
| 53 | [#51](https://github.com/jmtrachy/photo-post/issues/51) | Per-team kit learning from confirmed crops | [#49](https://github.com/jmtrachy/photo-post/issues/49), [#48](https://github.com/jmtrachy/photo-post/issues/48), [#37](https://github.com/jmtrachy/photo-post/issues/37) |

## M7 · v3 Player identification

Numbers, faces, identity fusion, opt-out, purge.

| # | Issue | Title | Depends on |
|---|---|---|---|
| 54 | [#52](https://github.com/jmtrachy/photo-post/issues/52) | Jersey number recognition | [#14](https://github.com/jmtrachy/photo-post/issues/14), [#36](https://github.com/jmtrachy/photo-post/issues/36), [#37](https://github.com/jmtrachy/photo-post/issues/37) |
| 55 | [#53](https://github.com/jmtrachy/photo-post/issues/53) | Face enrollment and matching (local only) | [#14](https://github.com/jmtrachy/photo-post/issues/14), [#37](https://github.com/jmtrachy/photo-post/issues/37), [#36](https://github.com/jmtrachy/photo-post/issues/36) |
| 56 | [#54](https://github.com/jmtrachy/photo-post/issues/54) | Identity fusion, burst propagation and confirm UI | [#52](https://github.com/jmtrachy/photo-post/issues/52), [#53](https://github.com/jmtrachy/photo-post/issues/53), [#28](https://github.com/jmtrachy/photo-post/issues/28) |
| 57 | [#55](https://github.com/jmtrachy/photo-post/issues/55) | Opt-out players: automatic flag/exclude | [#54](https://github.com/jmtrachy/photo-post/issues/54), [#38](https://github.com/jmtrachy/photo-post/issues/38) |
| 58 | [#56](https://github.com/jmtrachy/photo-post/issues/56) | Purge face data per player or per season | [#53](https://github.com/jmtrachy/photo-post/issues/53) |

## Notes

- **v1 done** = M0–M4 complete and one real game taken from start to commit. The 4–5 game trust phase
  in learning mode (band 0/100) follows, and is where accuracy is judged.
- M5 (learning) only pays off once several games have been reviewed; the taste model ([#47](https://github.com/jmtrachy/photo-post/issues/47)) needs roughly 5–10.
- [#37](https://github.com/jmtrachy/photo-post/issues/37) (manual player tagging) and [#36](https://github.com/jmtrachy/photo-post/issues/36) (team profiles) are in v1 because naming at commit needs them,
  and the tags become training data for v3 player identification.

## Revisit later

Postponed, and not part of v1.

| # | Issue | Title | Depends on |
|---|---|---|---|
| – | [#15](https://github.com/jmtrachy/photo-post/issues/15) | Image embeddings | [#12](https://github.com/jmtrachy/photo-post/issues/12) |
| – | [#73](https://github.com/jmtrachy/photo-post/issues/73) | Prune cached previews of old games | [#10](https://github.com/jmtrachy/photo-post/issues/10) |

- [#15](https://github.com/jmtrachy/photo-post/issues/15) is needed before the taste model ([#47](https://github.com/jmtrachy/photo-post/issues/47)), or sooner if burst grouping ([#16](https://github.com/jmtrachy/photo-post/issues/16)) doesn't work well without it.
