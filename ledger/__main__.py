"""Command-line entry point for the offline review workflow."""

import argparse
import json
import sqlite3
import sys
import tomllib
from pathlib import Path

from .demo import run_demo
from .inputs import InputError
from .report import STATUSES, export_report
from .store import ACTIONS, ACTORS, Ledger


def parser():
    command = argparse.ArgumentParser(description=__doc__)
    command.add_argument("--config", type=Path, help="Optional TOML settings file.")
    command.add_argument("--db", type=Path, help="SQLite ledger path.")
    command.add_argument("--actor", choices=ACTORS, help="Simulated actor alias.")
    sub = command.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("scan", help="Validate and scan a CSV snapshot.")
    scan.add_argument("folder", type=Path)
    scan.add_argument("--at", required=True, help="UTC evaluation timestamp.")
    sub.add_parser("scans", help="Show saved scan IDs.")
    sub.add_parser("rejections", help="Show rejected import diagnostics.")
    review = sub.add_parser("review", help="Read findings and evidence.")
    review.add_argument("scan", type=int)
    review.add_argument("--rule")
    review.add_argument("--department")
    review.add_argument("--status", choices=STATUSES)
    review.add_argument("--min-age", type=int, default=0)
    review.add_argument("--exceptions", action="store_true", help="Include accepted exceptions.")
    export = sub.add_parser("export", help="Write minimized CSV reports.")
    export.add_argument("scan", type=int)
    export.add_argument("folder", type=Path)
    history = sub.add_parser("history", help="Read a finding's occurrences and decisions.")
    history.add_argument("finding")
    decide = sub.add_parser("decide", help="Record a review event.")
    decide.add_argument("scan", type=int)
    decide.add_argument("finding")
    decide.add_argument("action", choices=ACTIONS)
    decide.add_argument("--reason", required=True)
    decide.add_argument("--at", help="Override the decision clock for a synthetic replay.")
    demo = sub.add_parser("demo", help="Generate the worked example in a new directory.")
    demo.add_argument("--fixtures", type=Path, default=Path("fixtures"))
    demo.add_argument("--output", type=Path, default=Path(".local/demo"))
    return command


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        config = {}
        if args.config:
            with args.config.open("rb") as file:
                config = tomllib.load(file)
        if any(
            key not in {"database", "actor"} or not isinstance(value, str)
            for key, value in config.items()
        ):
            raise ValueError("Config supports string values for database and actor.")
        actor = args.actor or config.get("actor", "reviewer-demo")
        ledger = Ledger(args.db or config.get("database", ".local/ledger.sqlite3"), actor)
        match args.command:
            case "scan":
                scan_id, created = ledger.scan(args.folder, args.at)
                print(f"Scan {scan_id} {'recorded' if created else 'reused'}.")
            case "scans":
                print(json.dumps(ledger.scans(), indent=2))
            case "rejections":
                print(json.dumps(ledger.rejected(), indent=2))
            case "review":
                rows = ledger.review(
                    args.scan,
                    rule=args.rule,
                    department=args.department,
                    status=args.status,
                    minimum_age=args.min_age,
                )
                result = {"findings": rows}
                if args.exceptions:
                    result["accepted_exceptions"] = ledger.accepted(args.scan)
                print(json.dumps(result, indent=2))
            case "export":
                for path in export_report(ledger, args.scan, args.folder):
                    print(path)
            case "history":
                occurrences, decisions = ledger.history(args.finding)
                print(json.dumps({"occurrences": occurrences, "decisions": decisions}, indent=2))
            case "decide":
                ledger.decide(args.scan, args.finding, args.action, args.reason, args.at)
                print("Review event recorded.")
            case "demo":
                print(run_demo(args.fixtures, args.output, actor), end="")
    except (InputError, OSError, ValueError, sqlite3.Error) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
