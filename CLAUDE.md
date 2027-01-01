# photo-post

A local macOS tool that culls, scores and names post-game soccer photos (Nikon Z8, ~1,500 NEF+JPEG per game).

## Read first
- `docs/requirements.md` — what the tool must do and why. Sections are numbered (§1a, §2c, …); issues reference them.
- `docs/ROADMAP.md` — the order to work the GitHub issues in.

## How to work
- Work through the roadmap in order. Don't start an issue until the issues it depends on are merged.
- One issue per branch and PR. Name branches `issue-<number>-<short-slug>`, and put `Closes #<number>` in the PR description.
- Each issue's PR also strikes through that issue's title in `docs/ROADMAP.md` (`~~Title~~`), so the roadmap shows what's done once the PR is merged.
- Keep each PR to the scope of its issue. If you find something out of scope, open a new issue instead of expanding the PR.
- If an issue conflicts with `docs/requirements.md`, or a requirement is ambiguous, stop and ask rather than guessing. Record decisions back in `docs/requirements.md`.

## Stack and conventions
- Python 3.12+, managed with `uv`. Lint/format with `ruff`, test with `pytest`.
- Target: macOS on Apple Silicon. Use the `mps` GPU backend where available, with a CPU fallback.
- Everything runs locally. Photos never leave the machine; no cloud services.
- No CI: `tools/check.sh` runs lint, format check and all tests locally, and must pass before a PR is opened.
- Tests that need ML models or real photos are marked `slow` / `photos`. They run locally with the rest. `photos` tests use only copies of photos, and skip themselves if the sample photos aren't there.

## Rules that are easy to get wrong
- **Never modify or delete original photos.** Commit only copies (§4b, §8e).
- **Human decisions are never overwritten by re-analysis.** Machine values and human values are stored separately (§8d).
- **Decisions with source `auto` are never used as training data** (§8b-ii).
- **`duplicate` culls train only the within-burst ranker**, not the quality model (§8c).
- **The total score is derived from the metric scores and is never user-editable** (§9b).
- **Precision over recall for rejects in v1:** when unsure, don't reject (§2c).
- **Exposure alone never triggers a reject** (§1b).
