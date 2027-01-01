-- Schema v1. Never edit a released migration: add a new numbered file instead.
-- Timestamps are ISO 8601 text, in UTC unless a comment says otherwise.

CREATE TABLE runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_folder TEXT NOT NULL,
    config TEXT NOT NULL,  -- JSON snapshot of the run's choices
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX runs_game_folder ON runs (game_folder);

CREATE TABLE photos (
    content_hash TEXT NOT NULL PRIMARY KEY CHECK (content_hash <> ''),
    jpg_path TEXT,  -- where the files were last seen
    nef_path TEXT,
    captured_at TEXT,  -- camera clock, no time zone, with microseconds
    created_at TEXT NOT NULL,
    CHECK (jpg_path IS NOT NULL OR nef_path IS NOT NULL)
);

CREATE TABLE run_photos (
    run_id INTEGER NOT NULL REFERENCES runs (id),
    photo_hash TEXT NOT NULL REFERENCES photos (content_hash),
    PRIMARY KEY (run_id, photo_hash)
);

CREATE INDEX run_photos_photo ON run_photos (photo_hash);

-- Machine values. Re-analysis may replace these.

CREATE TABLE exif (
    photo_hash TEXT NOT NULL PRIMARY KEY REFERENCES photos (content_hash),
    shutter_seconds REAL,
    aperture REAL,
    iso INTEGER,
    focal_length_mm REAL,
    camera_model TEXT,
    width INTEGER,
    height INTEGER,
    orientation INTEGER
);

-- One row per photo in a burst. A run has one current grouping.
CREATE TABLE bursts (
    run_id INTEGER NOT NULL,
    photo_hash TEXT NOT NULL,
    burst_number INTEGER NOT NULL,  -- from 1 within the run
    position INTEGER NOT NULL,  -- from 1 within the burst, in shooting order
    producer_version TEXT NOT NULL,
    PRIMARY KEY (run_id, photo_hash),
    UNIQUE (run_id, burst_number, position),
    FOREIGN KEY (run_id, photo_hash) REFERENCES run_photos (run_id, photo_hash)
);

-- Boxes are fractions of the upright image's width and height, from the top left.
CREATE TABLE detections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    photo_hash TEXT NOT NULL REFERENCES photos (content_hash),
    producer_version TEXT NOT NULL,
    label TEXT NOT NULL,
    confidence REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    box_left REAL NOT NULL,
    box_top REAL NOT NULL,
    box_width REAL NOT NULL,
    box_height REAL NOT NULL
);

CREATE INDEX detections_photo ON detections (photo_hash, producer_version);

CREATE TABLE metrics (
    photo_hash TEXT NOT NULL REFERENCES photos (content_hash),
    name TEXT NOT NULL,
    producer_version TEXT NOT NULL,
    raw_value REAL NOT NULL,
    score REAL NOT NULL CHECK (score BETWEEN 0 AND 100),
    passed INTEGER NOT NULL CHECK (passed IN (0, 1)),
    PRIMARY KEY (photo_hash, name, producer_version)
);

CREATE TABLE flags (
    photo_hash TEXT NOT NULL REFERENCES photos (content_hash),
    producer TEXT NOT NULL,  -- the check that raised the flag
    producer_version TEXT NOT NULL,
    reason TEXT NOT NULL,
    confidence REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    PRIMARY KEY (photo_hash, producer, producer_version, reason)
);

CREATE TABLE machine_decisions (
    photo_hash TEXT NOT NULL REFERENCES photos (content_hash),
    rules_version TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('keep', 'cull')),
    total_score REAL NOT NULL CHECK (total_score BETWEEN 0 AND 100),
    reasons TEXT NOT NULL,  -- JSON list
    created_at TEXT NOT NULL,
    PRIMARY KEY (photo_hash, rules_version)
);

-- Decisions that count. Rows with source 'human' are append-only: a change of
-- mind is a new row, and 'cleared' puts the photo back to unreviewed.

CREATE TABLE human_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    photo_hash TEXT NOT NULL REFERENCES photos (content_hash),
    run_id INTEGER NOT NULL REFERENCES runs (id),
    decision TEXT NOT NULL CHECK (decision IN ('keep', 'cull', 'cleared')),
    source TEXT NOT NULL CHECK (source IN ('human', 'auto')),
    cull_reason TEXT CHECK (cull_reason <> ''),
    rules_version TEXT,  -- the machine decision on screen at the time
    created_at TEXT NOT NULL,
    CHECK (cull_reason IS NULL OR decision = 'cull'),
    CHECK (decision <> 'cleared' OR source = 'human')
);

CREATE INDEX human_decisions_photo ON human_decisions (photo_hash, source, id);

CREATE UNIQUE INDEX human_decisions_one_auto ON human_decisions (photo_hash)
WHERE source = 'auto';

-- Changing an id is blocked too, because UPDATE OR REPLACE could use it to push
-- out a human row without firing the delete trigger.
CREATE TRIGGER human_decisions_no_update BEFORE UPDATE ON human_decisions
WHEN OLD.source = 'human' OR NEW.source = 'human' OR NEW.id <> OLD.id
BEGIN
    SELECT RAISE(ABORT, 'human decisions are append-only');
END;

CREATE TRIGGER human_decisions_no_delete BEFORE DELETE ON human_decisions
WHEN OLD.source = 'human'
BEGIN
    SELECT RAISE(ABORT, 'human decisions are append-only');
END;

-- INSERT OR REPLACE removes the old row without firing delete triggers.
CREATE TRIGGER human_decisions_no_replace BEFORE INSERT ON human_decisions
WHEN EXISTS (
    SELECT 1 FROM human_decisions WHERE id = NEW.id AND source = 'human'
)
BEGIN
    SELECT RAISE(ABORT, 'human decisions are append-only');
END;

-- The decision that applies to each reviewed photo: the latest human row, or the
-- auto row if no human has touched the photo.
CREATE VIEW current_decisions AS
SELECT d.*
FROM human_decisions AS d
WHERE d.decision <> 'cleared'
    AND d.id = COALESCE(
        (
            SELECT MAX(h.id) FROM human_decisions AS h
            WHERE h.photo_hash = d.photo_hash AND h.source = 'human'
        ),
        d.id
    );

-- Human corrections of a metric's score. Append-only. A NULL score clears the
-- correction, so the machine's score applies again.
CREATE TABLE metric_corrections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    photo_hash TEXT NOT NULL REFERENCES photos (content_hash),
    run_id INTEGER NOT NULL REFERENCES runs (id),
    metric_name TEXT NOT NULL,
    score REAL CHECK (score BETWEEN 0 AND 100),
    metric_version TEXT,  -- producer version of the score that was corrected
    created_at TEXT NOT NULL,
    CHECK (score IS NULL OR metric_version IS NOT NULL)
);

CREATE INDEX metric_corrections_photo
ON metric_corrections (photo_hash, metric_name, id);

CREATE TRIGGER metric_corrections_no_update BEFORE UPDATE ON metric_corrections
BEGIN
    SELECT RAISE(ABORT, 'metric corrections are append-only');
END;

CREATE TRIGGER metric_corrections_no_delete BEFORE DELETE ON metric_corrections
BEGIN
    SELECT RAISE(ABORT, 'metric corrections are append-only');
END;

CREATE TRIGGER metric_corrections_no_replace BEFORE INSERT ON metric_corrections
WHEN EXISTS (SELECT 1 FROM metric_corrections WHERE id = NEW.id)
BEGIN
    SELECT RAISE(ABORT, 'metric corrections are append-only');
END;

-- Players a person tagged on a photo. Editable, so a wrong tag can be removed.
CREATE TABLE player_tags (
    photo_hash TEXT NOT NULL REFERENCES photos (content_hash),
    player_name TEXT NOT NULL CHECK (player_name <> ''),
    created_at TEXT NOT NULL,
    PRIMARY KEY (photo_hash, player_name)
);
