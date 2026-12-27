import csv
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

import pytest

from ledger.__main__ import main
from ledger.demo import (
    BEFORE,
    CORRECTED,
    EXPIRY,
    RETURNED,
    copy_snapshot,
    corrected_snapshot,
    generate_large,
)
from ledger.detect import detect
from ledger.inputs import InputError, load_snapshot
from ledger.report import export_report, write_csv
from ledger.store import Ledger

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
EXPECTED = json.loads((FIXTURES / "expected.json").read_text(encoding="utf-8"))


def counts(rows):
    return Counter(row["rule"] for row in rows)


def fixture_bytes():
    return {path.name: path.read_bytes() for path in FIXTURES.glob("*.csv")}


@pytest.mark.parametrize(
    ("at", "profile"),
    [
        ("2026-02-01T00:00:00Z", "at_expiry"),
        ("2026-01-31T23:59:59Z", "before"),
    ],
)
def test_hand_authored_expected_cases(at, profile):
    rows, accepted = detect(load_snapshot(FIXTURES), at)
    actual = sorted(
        [row["rule"], row["identity"], row["subject"], row["source"][0]["line"]] for row in rows
    )
    assert actual == EXPECTED[profile]
    if profile == "before":
        assert len(accepted) == 1
        assert accepted[0]["exception_status"] == "valid"
        assert accepted[0]["exception"]["line"] == 2
    else:
        transfer = next(row for row in rows if row["rule"] == "AR-02")
        assert transfer["exception_status"] == "expired"
        assert transfer["department"] == "library"
        assert transfer["expected"] == ["library.catalog.edit"]
        assert transfer["observed"] == ["lab.inventory.read", "library.catalog.edit"]
        assert transfer["membership"]["line"] == 3
        assert transfer["role_policy"][0]["line"] == 3
        assert not accepted
    conflict = next(row for row in rows if row["rule"] == "AR-05")
    assert {source["line"] for source in conflict["source"]} == {5, 6}


def test_departure_and_transfer_are_effective_at_the_boundary():
    snapshot = load_snapshot(FIXTURES)
    before, _ = detect(snapshot, "2026-01-09T23:59:59Z")
    departed, _ = detect(snapshot, "2026-01-10T00:00:00Z")
    after, accepted = detect(snapshot, "2026-01-15T00:00:00Z")
    assert counts(before)["AR-01"] == 0
    assert counts(departed)["AR-01"] == 1
    assert counts(after)["AR-02"] == 0
    assert accepted[0]["department"] == "library"


def test_unauthorized_approver_cannot_waive(tmp_path):
    altered = tmp_path / "changed"
    copy_snapshot(FIXTURES, altered)
    approvals = altered / "exceptions.csv"
    approvals.write_text(
        approvals.read_text().replace("campus-sponsor", "campus-mover"), encoding="utf-8"
    )
    rows, accepted = detect(load_snapshot(altered), BEFORE)
    row = next(row for row in rows if row["rule"] == "AR-02")
    assert row["exception_status"] == "invalid approver"
    assert not accepted


def test_approval_never_suppresses_expired_grant(tmp_path):
    altered = tmp_path / "changed"
    copy_snapshot(FIXTURES, altered)
    grants = altered / "grants.csv"
    grants.write_text(
        grants.read_text().replace(
            "lab.inventory.read,campus-sponsor,2025-08-01T00:00:00Z,\n",
            "lab.inventory.read,campus-sponsor,2025-08-01T00:00:00Z,2026-01-20T00:00:00Z\n",
        ),
        encoding="utf-8",
    )
    rows, accepted = detect(load_snapshot(altered), BEFORE)
    result = next(row for row in rows if row["rule"] == "AR-03")
    assert result["identity"] == "campus-mover"
    assert result["exception_status"] == "not waivable"
    assert accepted[0]["identity"] == "campus-mover"


@pytest.mark.parametrize(
    ("filename", "append", "message"),
    [
        ("policy.csv", "lab-assistant,lab.inventory.read", "duplicate of line 2"),
        (
            "grants.csv",
            "campus-mover,lab.inventory.read,campus-sponsor,2025-08-01T00:00:00Z,",
            "duplicate of line 2",
        ),
        (
            "grants.csv",
            "nobody,library.catalog.edit,campus-sponsor,2026-01-01T00:00:00Z,",
            "unknown identity nobody",
        ),
        (
            "grants.csv",
            "campus-mover,library.catalog.edit,campus-sponsor,tomorrow,",
            "expected UTC timestamp",
        ),
        ("grants.csv", "too,few", "expected 5 fields"),
        (
            "memberships.csv",
            "campus-mover,finance,pay-operator,2026-02-01T00:00:00Z,",
            "window overlaps line 3",
        ),
        (
            "exceptions.csv",
            "campus-desk,student.queue.read,nobody,2026-01-01T00:00:00Z,2026-02-02T00:00:00Z,Handoff",
            "unknown approver nobody",
        ),
        (
            "exceptions.csv",
            "campus-desk,student.queue.read,campus-sponsor,2026-01-01T00:00:00Z,,Handoff",
            "requires an expiry",
        ),
        (
            "exceptions.csv",
            "campus-mover,lab.inventory.read,campus-sponsor,2026-01-20T00:00:00Z,2026-02-02T00:00:00Z,Handoff",
            "window overlaps line 2",
        ),
    ],
)
def test_rejected_snapshots_preserve_history(tmp_path, filename, append, message):
    altered = tmp_path / "changed"
    copy_snapshot(FIXTURES, altered)
    path = altered / filename
    line = len(path.read_text(encoding="utf-8").splitlines()) + 1
    with path.open("a", encoding="utf-8") as file:
        file.write(append + "\n")
    before = path.read_bytes()
    ledger = Ledger(tmp_path / "review.db", "reviewer-demo")
    initial, _ = ledger.scan(FIXTURES, BEFORE)
    with pytest.raises(InputError) as raised:
        ledger.scan(altered, EXPIRY)
    assert raised.value.issues == (f"{filename}:{line}: {message}",) or (
        len(raised.value.issues) == 1
        and raised.value.issues[0].startswith(f"{filename}:{line}: ")
        and message in raised.value.issues[0]
    )
    assert ledger.rejected()[0]["issues"] == list(raised.value.issues)
    assert [scan["id"] for scan in ledger.scans()] == [initial]
    assert path.read_bytes() == before


def test_lifecycle_review_rbac_and_exports(tmp_path):
    original = fixture_bytes()
    database = tmp_path / "review.db"
    ledger = Ledger(database, "reviewer-demo")
    viewer = Ledger(database, "viewer-demo")
    before, _ = ledger.scan(FIXTURES, BEFORE)
    assert ledger.scan(FIXTURES, BEFORE) == (before, False)
    owner = ledger.review(before, rule="AR-04")[0]
    with pytest.raises(PermissionError):
        viewer.scan(FIXTURES, EXPIRY)
    with pytest.raises(PermissionError):
        viewer.decide(before, owner["id"], "record-explanation", "notes", BEFORE)
    ledger.decide(before, owner["id"], "record-explanation", "internal note", BEFORE)
    expired, _ = ledger.scan(FIXTURES, EXPIRY)
    continued = viewer.review(
        expired, rule="AR-04", department="student-services", status="continuing", minimum_age=12
    )
    assert len(continued) == 1
    assert continued[0]["review_action"] == "record-explanation"
    assert not ledger.review(expired, minimum_age=13)
    transfer = ledger.review(expired, rule="AR-02")[0]
    ledger.decide(expired, transfer["id"], "request-review", "check handoff", EXPIRY)
    changed = tmp_path / "corrected"
    corrected_snapshot(FIXTURES, changed)
    resolved, _ = ledger.scan(changed, CORRECTED)
    closed = ledger.review(resolved, status="resolved")[0]
    assert closed["id"] == transfer["id"]
    assert closed["last_observed_scan"] == expired
    assert closed["episode"] == 1
    with pytest.raises(ValueError, match="open finding"):
        ledger.decide(resolved, transfer["id"], "request-review", "notes", CORRECTED)
    returned, _ = ledger.scan(FIXTURES, RETURNED)
    reopened = ledger.review(returned, status="reopened")[0]
    assert reopened["id"] == transfer["id"]
    assert reopened["episode"] == 2
    assert reopened["age_days"] == 0
    assert reopened["review_action"] is None
    assert ledger.scan(FIXTURES, EXPIRY) == (expired, False)
    assert len(ledger.scans()) == 4
    history, decisions = ledger.history(transfer["id"])
    assert [row["status"] for row in history] == ["new", "resolved", "reopened"]
    assert [(row["action"], row["episode"]) for row in decisions] == [("request-review", 1)]
    assert decisions[0]["reviewer"] == "reviewer-demo"
    with closing(sqlite3.connect(database)) as connection:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("DELETE FROM decisions")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("UPDATE decisions SET reason = 'changed'")
    details, breakdown = export_report(viewer, returned, tmp_path / "report")
    with details.open(newline="") as file:
        assert len(list(csv.DictReader(file))) == 5
    with breakdown.open(newline="") as file:
        assert sum(int(row["open"]) for row in csv.DictReader(file)) == 5
    for output in (details, breakdown):
        assert all(
            word not in output.read_text()
            for word in ("campus-", "internal note", "check handoff", "reviewer-demo")
        )
    assert fixture_bytes() == original


def test_policy_versions_are_independent_of_scan(tmp_path):
    changed = tmp_path / "changed"
    copy_snapshot(FIXTURES, changed)
    path = changed / "policy.csv"
    with path.open("a", encoding="utf-8") as file:
        file.write("library-assistant,lab.inventory.read\n")
    ledger = Ledger(tmp_path / "review.db", "reviewer-demo")
    ledger.scan(FIXTURES, BEFORE)
    with pytest.raises(ValueError, match="later"):
        ledger.scan(changed, BEFORE)
    new, _ = ledger.scan(changed, EXPIRY)
    assert not ledger.review(new, rule="AR-02")
    assert len({scan["policy_id"] for scan in ledger.scans()}) == 2


def test_seeded_large_fixture(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    generate_large(FIXTURES, first)
    generate_large(FIXTURES, second)
    assert {path.name: path.read_bytes() for path in first.iterdir()} == {
        path.name: path.read_bytes() for path in second.iterdir()
    }
    snapshot = load_snapshot(first)
    expected = EXPECTED["large_at_expiry"]
    assert len(snapshot.rows["staff"]) == expected["staff"]
    assert len(snapshot.rows["grants"]) == expected["observed_grants"]
    assert counts(detect(snapshot, EXPIRY)[0]) == expected["findings"]


def test_spreadsheet_escape(tmp_path):
    path = tmp_path / "guard.csv"
    write_csv(path, ("value",), [("=1+1",), (" +1",), ("@a",), ("-3",), ("\ttext",), ("ordinary",)])
    with path.open(newline="") as file:
        assert list(csv.reader(file))[1:] == [
            ["'=1+1"],
            ["' +1"],
            ["'@a"],
            ["'-3"],
            ["'\ttext"],
            ["ordinary"],
        ]


def test_cli_demo(tmp_path, capsys):
    output = tmp_path / "demo with spaces"
    assert main(["demo", "--fixtures", str(FIXTURES), "--output", str(output)]) == 0
    assert "reopened: scan 4, 5 open" in capsys.readouterr().out
    assert (output / "expired" / "findings.csv").is_file()
    assert (output / "summary.txt").is_file()
