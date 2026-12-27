PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS policy_versions (
    id TEXT PRIMARY KEY,
    document TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scans (
    id INTEGER PRIMARY KEY,
    fingerprint TEXT NOT NULL UNIQUE,
    as_of TEXT NOT NULL UNIQUE,
    policy_id TEXT NOT NULL REFERENCES policy_versions(id),
    source_hashes TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rejected_imports (
    id INTEGER PRIMARY KEY,
    as_of TEXT NOT NULL,
    issues TEXT NOT NULL,
    UNIQUE (as_of, issues)
);

CREATE TABLE IF NOT EXISTS findings (
    id TEXT PRIMARY KEY,
    rule TEXT NOT NULL,
    identity TEXT NOT NULL,
    subject TEXT NOT NULL,
    UNIQUE (rule, identity, subject)
);

CREATE TABLE IF NOT EXISTS occurrences (
    scan_id INTEGER NOT NULL REFERENCES scans(id),
    finding_id TEXT NOT NULL REFERENCES findings(id),
    status TEXT NOT NULL CHECK (status IN ('new', 'continuing', 'resolved', 'reopened')),
    episode INTEGER NOT NULL CHECK (episode > 0),
    episode_start TEXT NOT NULL,
    evidence TEXT NOT NULL,
    PRIMARY KEY (scan_id, finding_id)
);

CREATE INDEX IF NOT EXISTS occurrences_by_finding
ON occurrences(finding_id, scan_id);

CREATE TABLE IF NOT EXISTS accepted_exceptions (
    scan_id INTEGER NOT NULL REFERENCES scans(id),
    finding_id TEXT NOT NULL,
    evidence TEXT NOT NULL,
    PRIMARY KEY (scan_id, finding_id)
);

CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY,
    scan_id INTEGER NOT NULL,
    finding_id TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('request-review', 'record-explanation')),
    reason TEXT NOT NULL CHECK (length(trim(reason)) BETWEEN 1 AND 2000),
    at TEXT NOT NULL,
    reviewer TEXT NOT NULL,
    FOREIGN KEY (scan_id, finding_id) REFERENCES occurrences(scan_id, finding_id)
);

CREATE INDEX IF NOT EXISTS decisions_by_finding ON decisions(finding_id, id);

CREATE TRIGGER IF NOT EXISTS decisions_no_update
BEFORE UPDATE ON decisions BEGIN SELECT RAISE(ABORT, 'review history is append-only'); END;

CREATE TRIGGER IF NOT EXISTS decisions_no_delete
BEFORE DELETE ON decisions BEGIN SELECT RAISE(ABORT, 'review history is append-only'); END;

