"""Reproducible synthetic examples that never mutate the source fixtures."""

import csv
import random
import shutil

from .inputs import HEADERS
from .report import export_report
from .store import ACTORS, Ledger

BEFORE = "2026-01-20T00:00:00Z"
EXPIRY = "2026-02-01T00:00:00Z"
CORRECTED = "2026-03-01T00:00:00Z"
RETURNED = "2026-04-01T00:00:00Z"


def copy_snapshot(source, destination):
    destination.mkdir()
    for table in HEADERS:
        name = f"{table}.csv"
        shutil.copyfile(source / name, destination / name)


def corrected_snapshot(source, destination):
    copy_snapshot(source, destination)
    grants = destination / "grants.csv"
    with grants.open(encoding="utf-8", newline="") as file:
        rows = list(csv.reader(file))
    with grants.open("w", encoding="utf-8", newline="") as file:
        csv.writer(file).writerows(
            row for row in rows if row[:2] != ["campus-mover", "lab.inventory.read"]
        )


def generate_large(source, destination):
    copy_snapshot(source, destination)
    rng = random.Random(62419)
    assignments = (
        ("library", "library-assistant", "library.catalog.edit"),
        ("laboratory", "lab-assistant", "lab.inventory.read"),
        ("student-services", "student-assistant", "student.queue.read"),
    )
    with (
        (destination / "staff.csv").open("a", encoding="utf-8", newline="") as staff,
        (destination / "memberships.csv").open("a", encoding="utf-8", newline="") as memberships,
        (destination / "grants.csv").open("a", encoding="utf-8", newline="") as grants,
    ):
        staff_rows, membership_rows, grant_rows = map(csv.writer, (staff, memberships, grants))
        for number in range(1, 481):
            identity = f"campus-batch-{number:04}"
            department, role, permission = rng.choice(assignments)
            start = f"2025-08-{rng.randint(1, 28):02}T00:00:00Z"
            owner = "" if number % 40 == 0 else "campus-sponsor"
            staff_rows.writerow((identity, department, start, "", "employed", "no"))
            membership_rows.writerow((identity, department, role, start, ""))
            grant_rows.writerow((identity, permission, owner, start, ""))


def run_demo(fixtures, output, actor):
    if ACTORS[actor] != "reviewer":
        raise PermissionError("A simulated reviewer is required to run the demo.")
    output.mkdir(parents=True)
    corrected = output / "corrected-input"
    corrected_snapshot(fixtures, corrected)
    ledger = Ledger(output / "ledger.sqlite3", actor)

    before, _ = ledger.scan(fixtures, BEFORE)
    owner = next(row for row in ledger.review(before) if row["rule"] == "AR-04")
    ledger.decide(
        before, owner["id"], "record-explanation", "Inventory lists a retired alias.", BEFORE
    )
    expired, _ = ledger.scan(fixtures, EXPIRY)
    transfer = next(row for row in ledger.review(expired) if row["rule"] == "AR-02")
    ledger.decide(
        expired, transfer["id"], "request-review", "Confirm whether the lab handoff ended.", EXPIRY
    )
    repeat, created = ledger.scan(fixtures, EXPIRY)
    if (repeat, created) != (expired, False):
        raise RuntimeError("Repeated fixture scan was not idempotent.")
    closed, _ = ledger.scan(corrected, CORRECTED)
    reopened, _ = ledger.scan(fixtures, RETURNED)

    report = []
    for label, scan_id in [
        ("before", before),
        ("expired", expired),
        ("corrected", closed),
        ("reopened", reopened),
    ]:
        export_report(ledger, scan_id, output / label)
        rows = ledger.review(scan_id)
        opened = sum(row["status"] != "resolved" for row in rows)
        report.append(
            f"{label}: scan {scan_id}, {opened} open, {len(rows) - opened} resolved, "
            f"{len(ledger.accepted(scan_id))} accepted exceptions"
        )
    history, decisions = ledger.history(transfer["id"])
    report.extend(
        [
            f"repeat: scan {repeat} reused",
            f"transfer: {transfer['source'][0]['source']}:{transfer['source'][0]['line']}, {transfer['policy']}",
            "transfer history: "
            + ", ".join(f"{row['status']} (episode {row['episode']})" for row in history),
            f"transfer review events: {len(decisions)}, attached to episode {decisions[0]['episode']}",
        ]
    )
    large = output / "large-input"
    generate_large(fixtures, large)
    large_ledger = Ledger(output / "large.sqlite3", actor)
    large_id, _ = large_ledger.scan(large, EXPIRY)
    export_report(large_ledger, large_id, output / "large")
    report.append(f"large: {len(large_ledger.review(large_id))} open findings")
    summary = "\n".join(report) + "\n"
    (output / "summary.txt").write_text(summary, encoding="utf-8")
    return summary
