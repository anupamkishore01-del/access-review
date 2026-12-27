"""Validate a complete CSV snapshot before it can affect review history."""

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

HEADERS = {
    "staff": ("identity", "department", "starts", "ends", "status", "can_approve"),
    "memberships": ("identity", "department", "role", "starts", "ends"),
    "policy": ("role", "permission"),
    "grants": ("identity", "permission", "owner", "starts", "expires"),
    "exceptions": ("identity", "permission", "approver", "starts", "expires", "reason"),
}
DEPARTMENTS = {"library", "finance", "laboratory", "student-services"}
TOKEN = re.compile(r"[a-z][a-z0-9_.-]{0,63}\Z")


class InputError(ValueError):
    def __init__(self, issues):
        self.issues = tuple(issues)
        super().__init__("\n".join(self.issues))


def utc(value):
    """Use a single, second-resolution UTC representation in storage and filters."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value):
        raise ValueError("expected UTC timestamp YYYY-MM-DDTHH:MM:SSZ")
    datetime.fromisoformat(value)
    return value


def elapsed_days(start, end):
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)) // timedelta(days=1)


def in_window(at, start, end):
    return start <= at and (not end or at < end)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


@dataclass(frozen=True)
class Snapshot:
    rows: dict
    source_hashes: dict


def read_rows(path, headers, issues):
    source = path.name
    try:
        raw = path.read_bytes()
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    except (OSError, UnicodeError) as error:
        issues.append(f"{source}: {error}")
        return [], ""

    rows = []
    try:
        if tuple(next(reader, [])) != headers:
            issues.append(f"{source}:1: expected header {','.join(headers)}")
            return rows, ""
        while True:
            line = reader.line_num + 1
            fields = next(reader, None)
            if fields is None:
                break
            if len(fields) != len(headers):
                issues.append(f"{source}:{line}: expected {len(headers)} fields")
                continue
            rows.append(dict(zip(headers, fields)) | {"source": source, "line": line})
    except csv.Error as error:
        issues.append(f"{source}:{line}: {error}")
    return rows, hashlib.sha256(raw).hexdigest()


def row_error(table, row):
    required_tokens = {
        "staff": ("identity",),
        "memberships": ("identity", "role"),
        "policy": ("role", "permission"),
        "grants": ("identity", "permission"),
        "exceptions": ("identity", "permission", "approver"),
    }
    for field in required_tokens[table]:
        if not TOKEN.fullmatch(row[field]):
            return f"invalid {field}"
    if "department" in row and row["department"] not in DEPARTMENTS:
        return "invalid department"
    if "starts" in row:
        try:
            start = utc(row["starts"])
            end = row.get("ends", row.get("expires"))
            if end and utc(end) <= start:
                return "end must follow start"
        except ValueError as error:
            return str(error)
    if table == "staff":
        if row["status"] not in {"employed", "departed"}:
            return "invalid employment status"
        if bool(row["ends"]) != (row["status"] == "departed"):
            return "departed status requires an employment end, and vice versa"
        if row["can_approve"] not in {"yes", "no"}:
            return "can_approve must be yes or no"
    if table == "exceptions" and (not row["expires"] or not row["reason"].strip()):
        return "exception requires an expiry and approval reason"
    return None


def validate_links(rows, issues):
    staff = {row["identity"]: row for row in rows["staff"]}
    roles = {row["role"] for row in rows["policy"]}
    permissions = {row["permission"] for row in rows["policy"]}
    for table in ("memberships", "grants", "exceptions"):
        seen = {}
        for row in rows[table]:
            ref = f"{row['source']}:{row['line']}"
            if row["identity"] not in staff:
                issues.append(f"{ref}: unknown identity {row['identity']}")
            if table == "memberships":
                if row["role"] not in roles:
                    issues.append(f"{ref}: unknown role {row['role']}")
                key = (row["identity"],)
            else:
                key = (row["identity"], row["permission"])
            if table == "exceptions":
                if row["approver"] not in staff:
                    issues.append(f"{ref}: unknown approver {row['approver']}")
                if row["permission"] not in permissions:
                    issues.append(f"{ref}: unknown exception permission {row['permission']}")
            if table == "grants":
                reject_duplicate(seen, key, row, issues)
            else:
                reject_overlap(seen, key, row, issues)


def reject_duplicate(seen, key, row, issues):
    if key in seen:
        issues.append(f"{row['source']}:{row['line']}: duplicate of line {seen[key]}")
    else:
        seen[key] = row["line"]


def reject_overlap(seen, key, row, issues):
    end = row.get("ends", row.get("expires")) or "9999-12-31T23:59:59Z"
    intervals = seen.setdefault(key, [])
    for prior_start, prior_end, line in intervals:
        if row["starts"] < prior_end and prior_start < end:
            issues.append(f"{row['source']}:{row['line']}: window overlaps line {line}")
    intervals.append((row["starts"], end, row["line"]))


def load_snapshot(folder: Path):
    issues, rows, hashes = [], {}, {}
    for table, headers in HEADERS.items():
        parsed, hashes[table] = read_rows(folder / f"{table}.csv", headers, issues)
        rows[table] = []
        seen = {}
        for row in parsed:
            error = row_error(table, row)
            if error:
                issues.append(f"{row['source']}:{row['line']}: {error}")
                continue
            rows[table].append(row)
            if table in {"staff", "policy"}:
                reject_duplicate(
                    seen,
                    tuple(row[field] for field in headers[: 1 if table == "staff" else 2]),
                    row,
                    issues,
                )
    validate_links(rows, issues)
    if issues:
        raise InputError(issues)
    return Snapshot(rows, hashes)
