-- Which checks are done with which photos. A check that found nothing leaves no
-- other trace, so without this it would run again every time.
CREATE TABLE finished_checks (
    photo_hash TEXT NOT NULL REFERENCES photos (content_hash),
    producer_version TEXT NOT NULL,  -- names the check too, as in its results
    finished_at TEXT NOT NULL,
    PRIMARY KEY (photo_hash, producer_version)
);
