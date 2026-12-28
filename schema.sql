CREATE TABLE IF NOT EXISTS matches(
 id TEXT PRIMARY KEY, source_name TEXT NOT NULL UNIQUE, p1 TEXT NOT NULL, p2 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS points(
 id TEXT PRIMARY KEY, match_id TEXT NOT NULL REFERENCES matches(id), ordinal INTEGER NOT NULL,
 elapsed TEXT, set_no INTEGER, games1 INTEGER, games2 INTEGER, score1 TEXT, score2 TEXT,
 server INTEGER, winner INTEGER, set_winner INTEGER, serve_kmh INTEGER, rally_count INTEGER);
CREATE TABLE IF NOT EXISTS clips(
 id TEXT PRIMARY KEY, match_id TEXT NOT NULL REFERENCES matches(id), source_path TEXT NOT NULL,
 start_frame INTEGER NOT NULL, stop_frame INTEGER NOT NULL, fps DOUBLE PRECISION NOT NULL, cached INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS labels(
 id TEXT PRIMARY KEY, clip_id TEXT NOT NULL REFERENCES clips(id), ms INTEGER NOT NULL,
 action TEXT NOT NULL, detail TEXT);
CREATE TABLE IF NOT EXISTS rallies(
 id TEXT PRIMARY KEY, title TEXT NOT NULL, far_player TEXT, near_player TEXT,
 frames INTEGER, fps DOUBLE PRECISION, weak_fit INTEGER, replay TEXT);
CREATE TABLE IF NOT EXISTS shots(
 id TEXT PRIMARY KEY, rally_id TEXT NOT NULL REFERENCES rallies(id), frame INTEGER,
 side INTEGER, stroke TEXT, bounce INTEGER, direction TEXT, details TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tracks(
 id TEXT PRIMARY KEY, rally_id TEXT NOT NULL REFERENCES rallies(id), frame INTEGER, ball TEXT, far_xy TEXT, near_xy TEXT);
CREATE TABLE IF NOT EXISTS segments(
 id TEXT PRIMARY KEY, source_id TEXT NOT NULL, start_frame INTEGER, stop_frame INTEGER, fps DOUBLE PRECISION,
 candidate TEXT NOT NULL, score_text TEXT, server TEXT, rally_id TEXT);
CREATE TABLE IF NOT EXISTS books(
 id TEXT PRIMARY KEY, capture TEXT NOT NULL, received_ms BIGINT NOT NULL, source_ms BIGINT,
 venue TEXT NOT NULL, event TEXT NOT NULL, outcome TEXT NOT NULL, contract TEXT NOT NULL, bid DOUBLE PRECISION,
 ask DOUBLE PRECISION, bid_size DOUBLE PRECISION, ask_size DOUBLE PRECISION, levels TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS comparisons(
 id TEXT PRIMARY KEY, capture TEXT NOT NULL, event TEXT NOT NULL, observed_ms BIGINT NOT NULL,
 names TEXT NOT NULL, raw_gap DOUBLE PRECISION, modeled_gap DOUBLE PRECISION, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS candles(
 id TEXT PRIMARY KEY, ticker TEXT NOT NULL, end_ts BIGINT NOT NULL, bid DOUBLE PRECISION, ask DOUBLE PRECISION,
 volume DOUBLE PRECISION, description TEXT);
CREATE INDEX IF NOT EXISTS points_match ON points(match_id,ordinal);
CREATE INDEX IF NOT EXISTS labels_clip ON labels(clip_id,ms);
CREATE INDEX IF NOT EXISTS books_time ON books(event,received_ms);
CREATE INDEX IF NOT EXISTS comparison_time ON comparisons(event,observed_ms);
