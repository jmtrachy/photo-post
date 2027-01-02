# Photo Culling Tool — Requirements Questions

Questions to answer before building, roughly in order of how much each answer changes the design.

## 1. Inputs and environment
- [x] **1a.** Camera body/bodies and RAW format (CR3, NEF, ARW, …) — determines how embedded previews get extracted
  - **Answer:** Nikon Z8 (NEF), typically with a 70-200mm f/2.8 zoom.
  - *Design notes:* Z8 bursts can be very dense (20+ fps), so burst grouping matters a lot. f/2.8 at the long end gives shallow depth of field, which makes subject-crop sharpness a strong signal.
  - **Verified:** exiftool reads the Z8's AF point from both NEF and JPG. It shows where the camera was aiming, not what came out sharp, so it's only a clue to the primary subject and never rejects a photo on its own. Sharpness is measured on the subject, not at the AF point. See [`spikes/af-point.md`](spikes/af-point.md).
- [x] **1b.** RAW only, or RAW+JPEG?
  - **Answer:** The tool will have access to both RAW (NEF) and Fine JPEG for each shot. The software reads the JPEG when there is one (see below).
  - **Decided:** some games are shot JPEG-only, so a photo may have no NEF. That's normal and isn't warned about.
  - **Decided:** photos are read from the game folder and its `NEFs` and `JPGs` subfolders. Every other subfolder (`finals`, `keepers`, `culled`, …) is ignored. Names are matched ignoring capitalization, and two files of the same type with the same name stop the scan rather than being guessed at.
  - *Design notes:* Pair NEF+JPG by filename stem and treat each pair as one photo. Any rating/label must apply to both files (XMP sidecar for the NEF, embedded XMP for the JPEG, or whatever the review tool in 4a expects).
  - *Design notes (which file to analyze):* Leaning toward analyzing the JPEG and falling back to the full-size preview embedded in the NEF when no JPEG exists. Reasons: much faster, no RAW decoding (codec support for Nikon High Efficiency RAW varies), and the culling signals (focus, faces, jerseys, composition) are all visible in a processed JPEG. Caveat: a dark JPEG may be a recoverable RAW, so exposure alone should not trigger an automatic reject (or exposure should be checked against the RAW data).
  - **Decided:** the JPEG is analyzed, or the full-size JPEG embedded in the NEF when there's no JPEG. Each photo gets an upright preview, 2048px on the long edge, that later steps and the review UI work from. A check that needs finer detail can still read the original.
- [x] **1c.** Where files land after download, and whether that changes (local disk, external drive)
  - **Answer:** Files land locally, and the tool runs locally on the Mac. Not a web app for now; uploading ~50GB per game isn't acceptable.
  - *Design notes:* All analysis runs on-device (Apple Silicon GPU through `mps`/CoreML). The full-resolution files never leave the machine. Cache working data per game (downscaled previews, embeddings, scores), roughly 1–2GB, so re-runs and retraining don't re-read 50GB. Moving to a cloud setup later would only require syncing that small derived data, not the photos.
  - **Decided:** previews are kept until they are pruned by hand ([#73](https://github.com/jmtrachy/photo-post/issues/73), after v1). They are rebuilt if missing, as long as the original is still there.
  - **Decided:** game folders are on the **internal disk**, so a folder's path identifies its game. External drives aren't supported specially: a drive that mounts under another name would look like a new folder.
  - **Decided:** running the tool on a second copy of a game folder is rare or never, so file paths are stored once per photo, and the latest scan wins.
- [x] **1d.** Sports/levels shot — soccer only, or also indoor sports with harder lighting?
  - **Answer:** Assume soccer only (mostly what's shot now).
  - *Design notes:* Outdoor field, daylight or stadium lights. Players are usually small in the frame at distance, so detection and sharpness run on player crops, not the whole frame. A ball near the subject is probably a useful "action" signal. Keep sport-specific logic separate so other sports can be added later without a rewrite.

## 2. What "good" means
- [x] **2a.** Hard rejects: missed focus, subject motion blur, subject cropped, back of head only, other team only — which are always rejects, and which have exceptions (e.g. a blurry goal celebration)?
  - **Flag for review — muscle ripple at foot strike:** Frames where the leg muscles are visibly rippling or jiggling from impact (the shock of a foot landing travels through the thigh/calf), making the legs look unflattering. Described as legs "vibrating" or looking "chopped." This is a frozen moment, not a technical blur defect.
    - *Design notes:* Hard to detect directly, so treat it as a timing problem. Pose estimation (e.g. YOLO-pose) can estimate stride phase. Frames at or just after foot strike (planted foot under load) get penalized, and mid-stride or airborne frames are preferred. Within a burst this should be a strong ranking signal. A taste model trained on your rejects can also learn it from examples. **Decided:** it's one of the less reliable checks, so it lowers the score and the rank within the burst, but never rejects a photo on its own. It could become a reject later if it proves accurate.
  - **Always reject — focus missed the primary subject:** The camera focused on something in front of or behind the main action instead of the intended player. A common case is a player or ref running between the camera and the subject.
    - *Two variants to handle:*
      1. **Focus landed elsewhere:** a foreground/background player or the background is sharp while the primary subject is soft.
      2. **Subject blocked:** a near-camera player or ref (often blurry) covers a large part of the frame or the primary subject.
    - **Decision:** Focus on the blocking person/object is always a reject. A blocked shot with the subject still sharp is also a reject for v1. Possible later exception: a partial block (e.g. a line ref at the edge) where the players are still sharp and the shot could be cropped. Those may be worth keeping for a crop later.
    - *Design notes:* Give "blocked but subject sharp" its own label, separate from "focus on blocker," even though both are rejected in v1. Turning the exception on later (moving these to a "review / crop candidate" bucket) is then a config change, not a code change.
    - *Design notes:* The hard part is working out who the primary subject was meant to be. Candidate signals: the player tracked consistently across the burst, proximity to the ball, your team (from section 3), size/centering, and the AF point from the Nikon maker notes (see 1a). After that, compare the subject's crop sharpness against other people and the background; if something else is clearly sharper, it's a miss. A large, close, out-of-focus person covering the frame or the subject counts as blocked. With the shallow depth of field at f/2.8 and 200mm, the sharpness difference should usually be obvious, so this should be one of the more reliable checks.
  - **Always reject — other team only:** no player from your team is in the photo. This needs team identification, so it starts in v2.
  - **Flag for review, never an automatic reject:** muscle ripple, subject cropped, back of head only, and subject motion blur. Exposure is also only flagged (1b).
  - **Exceptions:** none in v1. A celebration gets no special treatment, but any rejected photo can still be kept during review.
- [x] **2b.** Max keepers per burst — always one, sometimes two?
  - **Answer:** For now, keep every good frame in a burst. No cap.
  - *Design notes:* Each frame is judged against the reject rules on its own merits, not only against its burst-mates. Bursts are still grouped and ranked: the ranking sets the order frames are shown in during review (best first), and the burst grouping lets the review tool collapse or expand a burst. Store a "near-duplicate of best frame" score so a cap (e.g. top N per burst) can be added later as a setting. Trade-off: the candidate pile will be bigger than with one per burst, which affects 2c and 6a.
  - **Decided:** bursts are grouped by capture time alone: a photo within **0.75 seconds** of the previous one joins its burst. The gap is a setting. In two whole games (1,994 photos) about 1 in 9 photos had none of the camera's own burst numbers, and time alone split none of the camera's bursts, so those numbers aren't used. Image embeddings are postponed until the taste model (9c) needs them, or until this grouping proves not good enough.
- [x] **2c.** Typical keeper count out of ~1,500 (the target)
  - **Answer:** About 90–100 keepers per 1,500 (≈6–7%).
  - **Initial expectation:** v1 is a win if it accurately removes about 10% of the photos (≈150 per game). Evolve it from there.
  - *Design notes:* v1 is judged on **reject precision**: nearly everything it rejects should be a true reject. How many it catches matters less. That fits the hard-reject rules in 2a (focus on blocker, focus behind subject, etc.) and argues for conservative thresholds; uncertain frames are left alone, not rejected. Measure it by replaying a game you've already culled: of the frames v1 rejected, how many were in your keepers? Target ≈0. Feeds into 6a/6b.
  - **Clarified:** "10%" means removing about 10% and leaving 90%. The number itself is arbitrary; the point is **accuracy over completeness** to start. It's a rough expectation, not a quota. The tool should never force itself to reject 10%; thresholds are set for precision, and the reject rate is whatever comes out.
  - **Trust phase:** Run v1 on 4–5 games while double-checking all of its work, then start iterating on improvements.
    - *Design notes:* The trust phase needs (1) a clear way to review everything the tool rejected, with the **reason** for each reject shown; (2) one-click override of a reject or a keep; (3) logging of every override. Those overrides are the best training data the project will get, and they double as the accuracy measurement for 6a. Make sure the trust phase also keeps the full set of rejects (see 5a).
- [x] **2d.** Favor your team generally, specific players, or everyone equally? (Decides whether team ID is a filter or a feature)
  - **Answer:** Your team generally. All of its players count the same.
  - *Design notes:* Team ID is both: a filter for photos with only the other team (2a), and a signal when choosing the primary subject and scoring. It starts in v2.

## 3. Teams
- [x] **3a.** Home and away jersey colors
  - **Answer:** The app asks a few setup questions at the start of each run. One is "which team do you care about?" You specify that team's **field player** jersey color and **keeper** jersey color separately, and the opponent's jersey color (3b).
  - **Later:** A "Teams" feature with saved team profiles (e.g. "MTA U16 Girls") that know each team's kits, so you pick from that team's few jersey colors instead of entering them each time.
  - *Design notes:*
    - The keeper wears a different kit, so the team classifier treats "our field kit" and "our keeper kit" as the same team. It must also avoid mixing up the opponent keeper's kit with ours.
    - Setup answers are saved with each run in the 7c store, so re-runs and the training history know which kits applied.
    - Team profiles can do more than store colors: each game's confirmed jersey crops can train that team's kit classifier, so recognition improves over the season. The same profile is the natural home for the roster (see 3c).
- [x] **3b.** Are opponent colors known ahead of time, or do they vary every game?
  - **Answer:** They're known before the run, so the setup questions ask for the opponent's jersey color.
- [x] **3c.** Jersey-number recognition in scope now, or later for the labeling step?
  - **Answer:** Later, but high value. Goal: identify players by **jersey number and/or face** and label photos automatically. Today this is done by hand, renaming files like `isabel_01.jpg`.
  - *Design notes:*
    - **Roster** lives in the team profile (3a): name and number for each player.
    - **Combine signals:** number recognition (OCR) fails often (turned body, folds, motion), and face recognition fails when the face is turned or small. Together they cover more. Identity can also carry across a burst: if Isabel is identified in frame 3, frames 1–8 of that burst are very likely her too.
    - **Face enrollment:** the same players all season, so a few confirmed photos per player is enough to start, with more added as labels get confirmed.
    - **Confidence + confirm:** labels come with confidence. Low-confidence ones get a quick confirm step in the review UI, and confirmations improve the model.
    - **Output:** store player names in the 7c database and as standard person/keyword metadata (XMP/IPTC "Person in Image"), then generate filenames like `isabel_01.jpg` from that.
    - **Multiple players in one photo:**
      - **2–3 players** (usually celebrations or non-action shots): **one copy per player**, e.g. the same image exported as both `isabel_04.jpg` and `lauren_07.jpg`.
      - **Large part of the team:** named `team_xx.jpg` instead of per-player copies.
      - *Design notes:* Store the photo once with a list of identified players. Copies are only created when exporting/uploading, so nothing is duplicated on disk or in the database. Numbering runs per player (and per `team`) within a game. **Format:** `name_xx.jpg` / `team_xx.jpg`, where `xx` is a sequence number zero-padded to two digits (`01`, `02`, … widening to three digits only if a set passes 99). It is a sequence number, not a jersey number. The cutoff between "2–3 players" and "team shot" is a setting. **Decided default:** 4+ identified players = team shot.
    - **Privacy:** Out of scope for now. Photos are deleted locally after a while, and the publishing tool makes it easy to remove players online. Families also get the process ahead of time and can opt their kids out.
    - *Opt-out feature (later):* mark opted-out players in the roster. Once identification works, any photo where an opted-out player is identified gets flagged or excluded automatically, so nothing depends on catching them by eye. Technical note: face embeddings and enrollment data in the 7c store persist across the season (that's what makes identification work) and are not removed when photos are deleted, so a per-player / per-season purge is worth having eventually.

## 4. Workflow and output
- [x] **4a.** Final review tool (Lightroom Classic, Photo Mechanic, Finder?) — decides output format: XMP ratings, color labels, folders
  - **Answer:** Review happens in this tool's own UI (see section 8). Writing to Lightroom/XMP isn't required for culling; editing tools only see the committed keepers.
- [x] **4b.** Does the tool ever move/delete files, or only tag them? (Recommendation: tag-only)
  - **Answer:** Never deletes. On commit it **copies** files into "keepers" and "culled" folders. Originals stay untouched.
- [x] **4c.** How it runs: CLI after download, folder watcher, or small UI
  - **Answer:** Started on a folder ("execute on folder XYZ"), asks setup questions, analyzes, then opens a local review UI. See section 8.
- [x] **4d.** Acceptable runtime per game
  - **Answer:** Up to **30 minutes** for about 1,500 photos, from the end of the setup questions until review can start.

## 5. Learning
- [ ] **5a.** Keep rejects from now on (move to a "rejected" folder instead of deleting) so the tool can learn from them?
- [x] **5b.** How many past games could be relabeled, if any
  - **Answer:** One for now. More will come from new games as they're shot.
  - *Design notes:* One game is enough for an early accuracy check, but not for held-out evaluation or the taste model (9c).
- [x] **5c.** Retrain automatically from final decisions, or only on demand?
  - **Answer:** Only on demand.

## 6. Success criteria
- [x] **6a.** Acceptable keep recall (suggested ~95%) and acceptable candidate-pile size
  - **Answer:** At least **95% keep recall**: the tool wrongly rejects at most 5 of about 95 keepers per game. This is the limit, not the goal. The aim is still close to zero, and when unsure it doesn't reject (2c).
  - There's no target for the size of the candidate pile. It's whatever is left after the rejects (2c).
- [x] **6b.** Definition of done for v1
  - **Answer:** The features work: milestones M0–M4 are built, and one real game has been taken from start to commit. Accuracy is judged afterwards, in the trust phase (2c), against the limit in 6a.

## 7. Tool mechanics (proposed)

**James's description:** The tool analyzes a folder of images and stores metadata for every file it keeps or rejects, which can be pulled up later. Each photo gets a **rating from 0 to 100** (100 = amazing, no-doubt keeper; 0 = forgot to take off the lens cap). A preview shows the folder with each file's score, **sorted by rating**, and makes clear **why** the tool decided what it did.

- **7a. Score vs. reject reasons.** Keep two things separate:
  - **Reject flags:** discrete, named reasons from 2a (e.g. `focus_on_blocker`, `focus_behind_subject`, `subject_blocked`), each with a confidence. Review flags (e.g. `muscle_ripple`) are stored the same way, but never reject a photo. A hard reject caps the score low, but the *reason* is what you review.
  - **Quality score (0–100):** an overall "how good is this frame" number, with its parts visible (subject sharpness, subject size/framing, action/timing, team, etc.).
  - Reason: a single number hides *why*. A sharp, well-framed shot with a ref blocking it and a dull but technically clean shot could both land at 40.
- **7b. What the score means changes over time.** In v1 the score is a hand-built combination of checks, useful for sorting but not calibrated. Once there's training data (trust phase, 5a), it becomes a learned score where higher really does mean "more likely to be a James keeper." Every score records which rules/model version produced it, so runs can be compared.
- **7c. Metadata store:** a local SQLite database.
  - **Decided:** settings and data live in a visible folder, `~/photopost/` (`config.toml` and `data/`), not a hidden one, so they're easy to find and back up. The `data_dir` setting can move the data elsewhere.
  - **Decided:** one database holds all games, because evaluation and learning work across runs. A photo can belong to several runs, and its decision follows it: a photo already reviewed in one run is reviewed in every run.
  - Key each photo by a **content hash**, not filename. Nikon `DSC_xxxx` names roll over and files get renamed or moved. Store file paths for both NEF and JPG.
    - **Decided:** the hash is the SHA-256 of the JPG, or of the NEF if there's no JPG. Editing a JPG in place, or adding a JPG to a NEF-only photo, therefore makes it a new, unreviewed photo.
    - **Decided:** capture time is the camera's own clock with sub-seconds and no time zone.
    - **Decided:** every resume scans the folder again. A photo whose files are gone leaves the run, but its record and decisions are kept.
  - Per photo: EXIF (time, shutter, aperture, ISO, AF point if available), burst ID and rank within burst, detected people/ball/pose, result of each check, quality score and its parts, reject flags, rules/model version, and **user decision + overrides with timestamp**.
  - The derived cache from 1c (previews, embeddings) sits next to it.
- **7d. Preview/review UI.** Leaning toward a local UI: either a backend served on localhost and viewed in a browser, or a native Mac app, depending on 7f. Nothing leaves the Mac (see 1c). Proposed features:
  - **Decided:** a local web page, served on 127.0.0.1 by the Review step of `photopost run` until Ctrl-C is pressed. It uses Python's built-in web server, and refuses requests from other websites.
  - Grid sorted by score; bursts collapsible, best frame first.
  - Click/hover a photo: score breakdown, reject reasons, plus **overlays** (subject box, AF point, sharpness heat map, pose skeleton) so you can *see* why. This is what makes the trust phase fast.
  - Filter by reject reason (e.g. "show everything flagged `focus_behind_subject`").
  - Keyboard shortcuts to keep/reject/override; every override logged (feeds 2c trust phase, 5a/5c).
  - A threshold slider that previews "what would be rejected at this cutoff" before anything is applied.
- **7e. Relation to other answers:** Whether decisions also get written to XMP for Lightroom etc. depends on 4a. The tool only tags/records and never deletes (pending 4b). This proposal is a strong lean for 4c.
- [ ] **7f. Language/stack. Leaning Python for v1 + trust phase** (model availability and iteration speed, not familiarity). Keep the analysis engine and the UI loosely coupled through the 7c data store, so a native Swift front end or Core ML port later isn't a rewrite. Options considered:
  - **Python:** where nearly all image models and training tools live (PyTorch, OpenCV, YOLO/pose, CLIP/DINOv2, LightGBM). Best for experimenting and training. Weaker for a polished native Mac app.
  - **Swift + Apple Vision/Core ML:** native, uses the Neural Engine, and has many needed checks built in (face detection, human body pose, OCR for jersey numbers, image similarity "feature prints," saliency, and on recent macOS an image aesthetics score; to verify). Best for a fast native Mac app. Poor for training custom models; those still get trained in Python and converted to Core ML.
  - **Hybrid:** train/experiment in Python, run in a Swift app with Core ML models.
  - Rust/C++/others: no image-model ecosystem advantage for this; skip.

## 8. Workflow (James's proposal + notes)

- **8a. Start:** "Execute on folder XYZ." The tool first asks about the game: which team, field/keeper jersey colors, etc. (see 3a).
  - *Notes:* Pre-fill with the last game's answers (and later from team profiles). Detection, sharpness and burst grouping don't depend on team colors, so they can start while the questions are being answered.
  - **Decided:** each game folder has one run. Running the folder again continues it without asking, goes through every step, and reuses what's already stored for each photo.
  - **Decided:** a game is asked the setup questions once, and later runs show its answers. `photopost run <folder> --setup` asks again, to change them. Answers are pre-filled from the same game, or else from the game answered most recently. Learning mode doesn't ask for the auto-decide thresholds, since its band is always 0/100 (9a).
- **8b. Analyze:** The tool runs its initial analysis over the folder.
  - **Decided:** each check has a version, and its results are kept until that version changes. Then it and every check that uses its results are redone, and nothing else. Older versions' results are kept, so they can be compared.
  - **Decided:** a check's flags are for review only, unless the check declares that they can reject a photo.
  - **Decided:** people and the ball are found with YOLO26 (size l, 1280px) from the `ultralytics` package, with its usage statistics turned off. Models are downloaded once, into the data folder. The package's license is AGPL-3.0, which matters if the tool is ever shared. See [`spikes/detection-model.md`](spikes/detection-model.md).
  - **Decided:** a photo that a check fails on is reported and tried again on the next run. The other photos carry on.
- **8b-ii. Auto-decide band:** A setting (asked at setup, remembered between runs) with two thresholds: below the **auto-cull** score a photo is culled without review, above the **auto-keep** score it's kept without review (e.g. <10 cull, >90 keep). Only photos in between go to review.
  - **Plan:** Start at **0 / 100** (review everything) for the first games, then tighten the band as trust grows.
  - *Notes:*
    - Record auto-decided photos as **"auto"**, distinct from human-reviewed, in the database and manifest.
    - **Auto decisions must not be used as training labels.** They're the model's own output, and training on them reinforces its mistakes. Only human-reviewed decisions teach it.
    - Offer a quick spot-check (a random sample of auto-culled and auto-kept photos) so the band can be checked as it tightens.
    - Auto-kept photos still need names confirmed (3c) before commit; that step can be its own quick pass.
- **8c. Review UI, one photo at a time:**
  - Photo with scores on the side: a **total score** plus a **score per metric**, all 0–100, each with a color bar.
  - A **recommendation** per photo: keep vs. cull.
  - **Proposed name** shown: one player, 2–3 players, or team (3c).
  - **Keyboard:** agree / agree with score adjustments / disagree with score adjustments.
    - **Agree is one keystroke/button** that accepts the recommendation and moves to the next photo. No score adjustment needed. Adjustments are only for when the tool got something wrong.
  - **Burst filmstrip (confirmed: very useful):** the photo's burst is shown as a filmstrip, replacing today's back-and-forth between files. Frames can be culled directly from the filmstrip.
    - **Cull reason "duplicate":** a frame culled because a sibling in the burst is better, not because it's bad on its own. This keeps "software rated it wrong" separate from "fine, but redundant."
    - *Notes:* This distinction matters for learning. "Duplicate" culls train the **within-burst ranker** (this frame is worse than that one). They don't teach the overall quality model that the frame is bad, so they won't drag down scores for good-but-redundant shots.
  - [x] **8c-i.** Should individual metrics (focus, leg-muscle smoothness, …) be 0–100 or booleans?
    - **Answer:** 0–100. Compute them as continuous values and show them as 0–100 bars with a visible **pass/fail line**. Booleans throw away information needed to tune thresholds and train, but the line still gives a yes/no answer at a glance.
  - *Notes / concerns:*
    - **Reviewing all 1,500 one at a time is today's process with extra steps.** It's right for the trust phase (2c), but long term the UI needs (1) a **grid "bulk confirm" view** for high-confidence rejects, grouped by reason, and (2) a review order of **least confident first** so attention goes where the tool is unsure. One-at-a-time becomes the mode for the uncertain middle.
    - **Show the burst alongside** (a filmstrip of neighboring frames). Picking within a burst is a comparison, which is hard to do one photo at a time.
    - **Keep the primary action a keep/cull keystroke.** Score adjustments are optional, not part of every decision. Most useful correction: "*this metric* is wrong" (e.g. tap to mark focus as misjudged), which trains better than editing the total.
    - Keys to edit/confirm the proposed name(s).
- **8d. Reviewed state / resume:** A photo counts as reviewed once it has an **approved score/decision**. Agreeing makes the machine's values the approved ones. Machine-proposed and human-approved values are both stored. Stopping midway and resuming picks up at the first unreviewed photo.
  - *Notes:* Store the decision (keep/cull), approved scores, any per-metric corrections, name edits, timestamp, and the rules/model version that produced the machine scores. Re-running analysis (e.g. after a model update) must **never overwrite** human decisions; it only refreshes machine values.
    - **Decided:** human decisions and metric corrections are append-only. Changing one adds a new entry and the latest entry counts. Undoing one adds a `cleared` entry, which makes the photo unreviewed again. The database itself blocks edits and deletes of human entries.
- **8e. Commit:** After everything is reviewed, a commit step **copies** files into `keepers/` and `culled/` folders, with metadata stored alongside (or in the database). Keepers are renamed by subject (`DSC_1111.jpg` → `lauren_xx.jpg`).
  - *Notes:*
    - **Disk space:** copying a 50GB game roughly doubles it. If source and destination are on the same APFS volume, use **APFS clone copies** (copy-on-write): they're instant and take no extra space until edited. Across volumes (e.g. to an external drive) they're real copies.
    - Copy and rename the **NEF alongside the JPEG** for keepers (`lauren_03.jpg` + `lauren_03.nef`), since RAW is used for lighting fixes.
    - Multi-player photos produce one copy per player at commit (3c). Number in capture-time order.
    - Write a **manifest** (e.g. `manifest.json` or CSV) into each output folder: new name ↔ original name, content hash, scores, decision, players. The folders then describe themselves even without the database, and the rename can be traced back later.
    - Commit should be re-runnable (re-commit after changes) without creating duplicate files.
    - The `culled/` copy is what preserves rejects for training (5a).

## 9. Modes and learning

- **9a. Two modes, chosen at setup:**
  - **Get-it-done mode:** analysis plus fast review. Uses the auto-decide band (8b-ii), and the main input is keep/cull.
  - **Learning mode:** every photo is reviewed (the band is forced to 0/100), with full scores, so the system can be adjusted from the results.
  - *Notes:* **Get-it-done decisions should still be recorded and used.** Every keep/cull and "duplicate" made there is a real human label, at no extra effort. The modes differ in *how much is asked*, not in *whether the result is kept*. Training uses:
    - get-it-done → keep/cull + duplicate labels (decision-level)
    - learning → all of that **plus** per-metric score labels
    - auto-decided photos → never (8b-ii)
- **9b. Learning-mode review rules:**
  - Each photo shows all metric scores, the total, and a keep/cull recommendation.
  - **Agree** = agree with the keep/cull decision **and** all the scores.
  - **Adjusting any score** clears the keep/cull recommendation and requires an explicit keep/cull choice.
  - *Notes:*
    - **Agree means "close enough," not "exact."** Expect to hit agree when a score is off by a few points. Treat agree as "no meaningful objection," and suggest a rule of thumb (e.g. only adjust if a score is off by more than ~15). Otherwise learning sessions become exhausting and get skipped.
    - **The forced keep/cull after an adjustment is useful beyond accuracy:** record whether the explicit choice matches what the *adjusted* scores would imply. That separates two kinds of error:
      - *Perception error:* a metric was measured wrong (e.g. focus scored 80, actually 30) → fix the detector/metric.
      - *Judgment error:* metrics were right, but they're combined wrong (e.g. great moment, slightly soft, still a keeper) → fix the weights/thresholds that turn metrics into a decision.
    - **Decided: the total score is derived only from the individual metric scores and is never user-editable.** Judgment errors show up as a keep/cull choice that disagrees with what the metrics imply, not as an edited total.
- [ ] **9c. How learning works (proposed, under discussion):** Both ML and code changes, at different layers. **Weights update automatically; code changes are deliberate and made by a person** (with Claude's help), driven by error reports. No self-modifying code.
  - **Layer 1: pretrained perception models (frozen).** Person/ball detection, pose, faces, image embeddings (YOLO, pose, CLIP/DINOv2-style). Used as-is, not retrained on James's data early on (too little data, little gain). Fine-tuning later is possible for specific needs (e.g. jersey kits, faces in 3a/3c).
  - **Layer 2: metric calibration (learned, automatic).** Raw measurements (e.g. sharpness variance on the subject crop) get mapped to 0–100 with a calibration curve fitted to James's per-metric scores from learning mode. A "focus 70" then comes to mean what James means by 70.
  - **Layer 3: small learned heads (learned, automatic).** Lightweight models trained on top of frozen embeddings for things with no formula: e.g. muscle ripple, general "is this a good photo" taste. Trains in seconds to minutes on the Mac.
  - **Layer 4: decision layer (learned, automatic).**
    - Metric scores → total → keep/cull: weights/thresholds learned from keep/cull labels (incl. get-it-done mode). Fixes *judgment errors* (9b).
    - Within-burst ranker learned from "duplicate" culls (8c).
  - **Layer 5: code (manual).** When the error reports show a metric is fundamentally wrong (e.g. sharpness fooled by grass texture) or a new concept is needed (a new reject reason, a new metric), the code is changed. Fixes *perception errors* that calibration can't.
  - **Retraining cycle:**
    1. Triggered on demand (e.g. after a learning session), not silently in the background.
    2. Produces a **candidate version** of the learned layers 2–4.
    3. **Evaluated by replay** on held-out games James has already reviewed: reject precision (2c), keep recall (6a), per-metric agreement.
    4. **Promoted only if it beats the current version**; otherwise discarded. Every version is kept, so rollback is one command.
    5. An **error report** lists the biggest disagreements grouped by metric/reason. That's the input for Layer 5 code changes.
  - **Data reality:** early on, only Layers 2 and 4 have enough data to learn from. The taste model (Layer 3) needs roughly 5–10 fully reviewed games before it's trustworthy.

## Suggested phasing
- **v1:** burst grouping, within-burst ranker, obvious-reject filter
- **v2:** team identification (jersey color)
- **v3:** player identification (jersey number + face + roster) and auto-labeling. Flagged as high value; consider moving up once v1 is trusted.

## Known risk
Without the full RAW set (keeps *and* rejects) from at least a few more games, the taste-model part will be weak. Burst ranking and hard-reject rules will still work.
