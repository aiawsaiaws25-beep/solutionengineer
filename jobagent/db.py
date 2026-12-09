import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id            INTEGER PRIMARY KEY,
    source        TEXT NOT NULL,          -- greenhouse | lever | ashby | workable
    source_id     TEXT NOT NULL,
    company       TEXT NOT NULL,
    title         TEXT NOT NULL,
    location      TEXT,
    role_family   TEXT,
    region        TEXT,                   -- uae | gcc | remote
    url           TEXT,
    description   TEXT,
    department    TEXT,
    employment_type TEXT,
    workplace_type  TEXT,
    salary_raw    TEXT,                   -- salary text as published by the ATS, if any
    posted_at     TEXT,
    first_seen    TEXT NOT NULL,
    last_seen     TEXT NOT NULL,
    is_active     INTEGER NOT NULL DEFAULT 1,
    fingerprint   TEXT NOT NULL,
    duplicate_of  INTEGER REFERENCES jobs(id),
    UNIQUE (source, source_id)
);
CREATE INDEX IF NOT EXISTS ix_jobs_fp ON jobs(fingerprint);
CREATE INDEX IF NOT EXISTS ix_jobs_active ON jobs(is_active);

CREATE TABLE IF NOT EXISTS extractions (
    job_id      INTEGER PRIMARY KEY REFERENCES jobs(id),
    method      TEXT NOT NULL,            -- claude | keywords
    model       TEXT,
    data        TEXT NOT NULL,            -- JSON (see extract.JobFacts)
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cvs (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    text        TEXT NOT NULL,
    profile     TEXT,                     -- JSON (see matching.CVProfile)
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS matches (
    cv_id       INTEGER NOT NULL REFERENCES cvs(id),
    job_id      INTEGER NOT NULL REFERENCES jobs(id),
    quick_score REAL NOT NULL,            -- 0-100, text similarity + skill coverage
    ai_score    REAL,                     -- 0-100, Claude's judgement (top jobs only)
    analysis    TEXT,                     -- JSON (see matching.FitAnalysis)
    cover_letter TEXT,
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (cv_id, job_id)
);

CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    stats       TEXT
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect(path=None):
    path = path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    try:
        yield con
        con.commit()
    finally:
        con.close()


def rows(con, sql, params=()):
    return [dict(r) for r in con.execute(sql, params).fetchall()]


def loads(s):
    return json.loads(s) if s else None
