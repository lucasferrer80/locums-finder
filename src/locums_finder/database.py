from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER NOT NULL
);
INSERT INTO schema_version(version)
SELECT 1 WHERE NOT EXISTS (SELECT 1 FROM schema_version);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    input_name TEXT,
    inserted_count INTEGER NOT NULL DEFAULT 0,
    changed_count INTEGER NOT NULL DEFAULT 0,
    duplicate_count INTEGER NOT NULL DEFAULT 0,
    blocked_count INTEGER NOT NULL DEFAULT 0,
    rejected_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS postings (
    id INTEGER PRIMARY KEY,
    identity_key TEXT NOT NULL UNIQUE,
    fingerprint TEXT NOT NULL,
    source TEXT NOT NULL,
    source_url TEXT,
    source_posting_id TEXT,
    title TEXT NOT NULL,
    specialty TEXT NOT NULL,
    facility_name TEXT,
    city TEXT,
    state TEXT,
    region TEXT,
    coverage_type TEXT,
    start_date TEXT,
    end_date TEXT,
    schedule TEXT,
    shift_details TEXT,
    call_details TEXT,
    callback_details TEXT,
    weekend_details TEXT,
    quoted_compensation TEXT,
    normalized_rate_json TEXT,
    modeled_income REAL,
    model_assumptions_json TEXT,
    official_contact_route TEXT,
    evidence_excerpt TEXT,
    facility_inference TEXT,
    facility_confidence INTEGER,
    facility_evidence TEXT,
    facility_alternatives_json TEXT,
    facility_missing_information_json TEXT,
    missing_information_json TEXT,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    payload_json TEXT NOT NULL,
    ranking_score REAL NOT NULL DEFAULT 0,
    ranking_explanation TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS posting_history (
    id INTEGER PRIMARY KEY,
    posting_id INTEGER NOT NULL REFERENCES postings(id),
    run_id INTEGER NOT NULL REFERENCES runs(id),
    changed_at TEXT NOT NULL,
    changed_fields_json TEXT NOT NULL,
    previous_fingerprint TEXT NOT NULL,
    new_fingerprint TEXT NOT NULL,
    previous_payload_json TEXT NOT NULL,
    new_payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS run_items (
    run_id INTEGER NOT NULL REFERENCES runs(id),
    posting_id INTEGER NOT NULL REFERENCES postings(id),
    appearance_reason TEXT NOT NULL CHECK (appearance_reason IN ('new', 'material_change')),
    PRIMARY KEY (run_id, posting_id)
);

CREATE TABLE IF NOT EXISTS source_events (
    id INTEGER PRIMARY KEY,
    run_id INTEGER REFERENCES runs(id),
    source TEXT NOT NULL,
    source_url TEXT,
    status TEXT NOT NULL CHECK (status IN ('blocked', 'failed')),
    reason TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rejected_records (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    reason TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    rejected_at TEXT NOT NULL
);
"""


def connect(database: str | Path, *, read_only: bool = False) -> sqlite3.Connection:
    path = Path(database).expanduser().resolve()
    if read_only:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(database: str | Path) -> None:
    with connect(database) as connection:
        connection.executescript(SCHEMA)
