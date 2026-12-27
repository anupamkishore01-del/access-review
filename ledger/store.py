"""Transactional SQLite ledger and simulated application access control."""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from .detect import detect, policy_version
from .inputs import InputError, canonical, digest, elapsed_days, load_snapshot, utc

ACTORS = {"reviewer-demo": "reviewer", "viewer-demo": "viewer"}
ACTIONS = {"request-review": "Request review", "record-explanation": "Record explanation"}


def require(alias, write=False):
    role = ACTORS.get(alias)
    if role is None or (write and role != "reviewer"):
        raise PermissionError(
            "A simulated reviewer is required for this action."
            if write
            else "Unknown simulated alias."
        )


def now():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Ledger:
    def __init__(self, database, actor):
        require(actor)
        self.database = Path(database)
        self.actor = actor

    def connect(self):
        self.database.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database)
        connection.row_factory = sqlite3.Row
        try:
            connection.executescript(
                Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
            )
        except Exception:
            connection.close()
            raise
        return connection

    def scan(self, folder, at):
        require(self.actor, write=True)
        utc(at)
        try:
            snapshot = load_snapshot(Path(folder))
        except InputError as error:
            with closing(self.connect()) as connection, connection:
                connection.execute(
                    "INSERT OR IGNORE INTO rejected_imports(as_of, issues) VALUES (?, ?)",
                    (at, canonical(error.issues)),
                )
            raise
        policy_id, policy = policy_version(snapshot)
        fingerprint = digest([at, policy_id, snapshot.source_hashes])
        findings, accepted = detect(snapshot, at)

        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT id FROM scans WHERE fingerprint = ?", (fingerprint,)
            ).fetchone()
            if existing:
                return existing["id"], False
            latest = connection.execute(
                "SELECT as_of FROM scans ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if latest and at <= latest["as_of"]:
                raise ValueError(
                    "A changed snapshot requires an as-of timestamp later than the latest scan."
                )
            connection.execute(
                "INSERT OR IGNORE INTO policy_versions VALUES (?, ?)",
                (policy_id, canonical(policy)),
            )
            scan_id = connection.execute(
                "INSERT INTO scans(fingerprint, as_of, policy_id, source_hashes) VALUES (?, ?, ?, ?)",
                (fingerprint, at, policy_id, canonical(snapshot.source_hashes)),
            ).lastrowid
            save_occurrences(connection, scan_id, at, findings, accepted)
            return scan_id, True

    def scans(self):
        with closing(self.connect()) as connection:
            return [
                dict(row)
                for row in connection.execute(
                    "SELECT id, as_of, policy_id FROM scans ORDER BY id DESC"
                )
            ]

    def rejected(self):
        with closing(self.connect()) as connection:
            return [
                dict(row) | {"issues": json.loads(row["issues"])}
                for row in connection.execute(
                    "SELECT as_of, issues FROM rejected_imports ORDER BY id DESC"
                )
            ]

    def review(self, scan_id, *, rule=None, department=None, status=None, minimum_age=0):
        with closing(self.connect()) as connection:
            scan = connection.execute("SELECT * FROM scans WHERE id = ?", (scan_id,)).fetchone()
            if scan is None:
                raise ValueError(f"Unknown scan {scan_id}.")
            rows = connection.execute(
                """
                SELECT o.*, a.action AS review_action FROM occurrences o
                LEFT JOIN decisions a ON a.id = (
                    SELECT d.id FROM decisions d
                    JOIN occurrences prior ON prior.scan_id = d.scan_id AND prior.finding_id = d.finding_id
                    WHERE d.finding_id = o.finding_id AND prior.episode = o.episode AND d.scan_id <= o.scan_id
                    ORDER BY d.id DESC LIMIT 1
                )
                WHERE o.scan_id = ? ORDER BY o.finding_id
                """,
                (scan_id,),
            )
            results = []
            for row in rows:
                age = elapsed_days(row["episode_start"], scan["as_of"])
                data = json.loads(row["evidence"])
                if age < minimum_age or (status and row["status"] != status):
                    continue
                if (rule and data["rule"] != rule) or (
                    department and data["department"] != department
                ):
                    continue
                results.append(
                    data
                    | {
                        "status": row["status"],
                        "episode": row["episode"],
                        "age_days": age,
                        "review_action": row["review_action"],
                    }
                )
            return sorted(
                results,
                key=lambda row: (row["rule"], row["department"], row["identity"], row["subject"]),
            )

    def accepted(self, scan_id):
        with closing(self.connect()) as connection:
            return [
                json.loads(row["evidence"])
                for row in connection.execute(
                    "SELECT evidence FROM accepted_exceptions WHERE scan_id = ? ORDER BY finding_id",
                    (scan_id,),
                )
            ]

    def history(self, finding_id):
        with closing(self.connect()) as connection:
            occurrences = connection.execute(
                """
                SELECT o.scan_id, s.as_of, o.episode, o.status FROM occurrences o
                JOIN scans s ON s.id = o.scan_id
                WHERE o.finding_id = ? ORDER BY o.scan_id
                """,
                (finding_id,),
            )
            decisions = connection.execute(
                """
                SELECT d.scan_id, o.episode, d.action, d.reason, d.at, d.reviewer FROM decisions d
                JOIN occurrences o ON o.scan_id = d.scan_id AND o.finding_id = d.finding_id
                WHERE d.finding_id = ? ORDER BY d.id
                """,
                (finding_id,),
            )
            return [dict(row) for row in occurrences], [dict(row) for row in decisions]

    def decide(self, scan_id, finding_id, action, reason, at=None):
        require(self.actor, write=True)
        reason = reason.strip()
        at = utc(now() if at is None else at)
        if action not in ACTIONS or not 1 <= len(reason) <= 2000:
            raise ValueError("Choose an action and enter a reason of 1 to 2,000 characters.")
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            latest = connection.execute(
                "SELECT id, as_of FROM scans ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if latest is None or scan_id != latest["id"]:
                raise ValueError("Review actions require the latest scan.")
            if at < latest["as_of"]:
                raise ValueError("Decision timestamp must be on or after the scan.")
            occurrence = connection.execute(
                "SELECT status FROM occurrences WHERE scan_id = ? AND finding_id = ?",
                (scan_id, finding_id),
            ).fetchone()
            if occurrence is None or occurrence["status"] == "resolved":
                raise ValueError("Choose an open finding.")
            last_event = connection.execute(
                "SELECT at FROM decisions WHERE finding_id = ? ORDER BY id DESC LIMIT 1",
                (finding_id,),
            ).fetchone()
            if last_event and at < last_event["at"]:
                raise ValueError(
                    "Decision timestamp precedes the latest decision for this finding."
                )
            connection.execute(
                "INSERT INTO decisions(scan_id, finding_id, action, reason, at, reviewer) VALUES (?, ?, ?, ?, ?, ?)",
                (scan_id, finding_id, action, reason, at, self.actor),
            )


def save_occurrences(connection, scan_id, at, findings, accepted):
    previous = {
        row["finding_id"]: row
        for row in connection.execute(
            """
            SELECT o.* FROM occurrences o
            JOIN (SELECT finding_id, max(scan_id) AS scan_id FROM occurrences GROUP BY finding_id) latest
            USING (finding_id, scan_id)
            """
        )
    }
    waived = {row["id"]: row for row in accepted}
    for row in accepted:
        connection.execute(
            "INSERT INTO accepted_exceptions VALUES (?, ?, ?)", (scan_id, row["id"], canonical(row))
        )
    for row in findings:
        key = row["id"]
        prior = previous.pop(key, None)
        if prior is None:
            connection.execute(
                "INSERT INTO findings VALUES (?, ?, ?, ?)",
                (key, row["rule"], row["identity"], row["subject"]),
            )
            status, episode, start = "new", 1, at
        elif prior["status"] == "resolved":
            status, episode, start = "reopened", prior["episode"] + 1, at
        else:
            status, episode, start = "continuing", prior["episode"], prior["episode_start"]
        connection.execute(
            "INSERT INTO occurrences VALUES (?, ?, ?, ?, ?, ?)",
            (scan_id, key, status, episode, start, canonical(row)),
        )
    for key, prior in previous.items():
        if prior["status"] == "resolved":
            continue
        # Preserve the last observed source separately from any current exception evidence.
        evidence = json.loads(prior["evidence"])
        evidence["last_observed_scan"] = prior["scan_id"]
        if key in waived:
            evidence["resolution_exception"] = waived[key]
        connection.execute(
            "INSERT INTO occurrences VALUES (?, ?, 'resolved', ?, ?, ?)",
            (scan_id, key, prior["episode"], prior["episode_start"], canonical(evidence)),
        )
