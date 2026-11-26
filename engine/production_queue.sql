CREATE TABLE jobs (
    id INTEGER PRIMARY KEY, episode_id TEXT NOT NULL, brief_path TEXT NOT NULL,
    brief_sha256 TEXT NOT NULL, due_at_utc TEXT NOT NULL, next_attempt_at_utc TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('queued','leased','waiting_review','retry_wait','ready','blocked','cancelled')),
    attempt_count INTEGER NOT NULL DEFAULT 0, lease_token TEXT, lease_until_utc TEXT,
    reason TEXT NOT NULL DEFAULT '', UNIQUE(episode_id,brief_sha256),
    CHECK((state='leased') = (lease_token IS NOT NULL AND lease_until_utc IS NOT NULL)),
    CHECK((lease_token IS NULL) = (lease_until_utc IS NULL)));
CREATE UNIQUE INDEX active_revision ON jobs(episode_id)
    WHERE state IN ('queued','leased','waiting_review','retry_wait');
CREATE UNIQUE INDEX single_lease ON jobs(state) WHERE state='leased';
CREATE TABLE attempts (
    job_id INTEGER NOT NULL REFERENCES jobs(id), attempt_no INTEGER NOT NULL,
    stage TEXT NOT NULL CHECK(stage IN ('run_preview','run_final')), started_at_utc TEXT NOT NULL,
    finished_at_utc TEXT, result TEXT, exit_code INTEGER, evidence_json TEXT, elapsed_s REAL,
    PRIMARY KEY(job_id,attempt_no));
CREATE TABLE settings (key TEXT PRIMARY KEY,value TEXT NOT NULL);
INSERT INTO settings VALUES ('paused','0');
PRAGMA user_version=1;
