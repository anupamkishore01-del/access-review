"""Export a minimized CSV and counts, with no reviewer event data."""

import csv
from collections import Counter
from pathlib import Path

from .policy import RULES

STATUSES = ("new", "continuing", "resolved", "reopened")


def spreadsheet_cell(value):
    if isinstance(value, str) and (
        value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@"))
    ):
        return "'" + value
    return value


def write_csv(path, headers, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(headers)
        writer.writerows([spreadsheet_cell(cell) for cell in row] for row in rows)


def export_report(ledger, scan_id, folder):
    rows = ledger.review(scan_id)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    details = folder / "findings.csv"
    breakdown = folder / "by-rule.csv"
    write_csv(
        details,
        ("rule", "department", "status", "episode_age_days"),
        ((row["rule"], row["department"], row["status"], row["age_days"]) for row in rows),
    )
    counts = Counter((row["rule"], row["status"]) for row in rows)
    write_csv(
        breakdown,
        ("rule", *STATUSES, "open"),
        (
            (
                rule,
                *(counts[rule, status] for status in STATUSES),
                sum(counts[rule, status] for status in STATUSES if status != "resolved"),
            )
            for rule in sorted(RULES)
        ),
    )
    return details, breakdown
