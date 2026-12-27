# Access Review Ledger

Review synthetic college entitlement exports against a local role policy. The Python CLI validates and evaluates CSV snapshots, SQLite preserves review history, and Streamlit gives reviewers a filterable evidence view.

## Run the worked example

From the extracted `access-review` folder in PowerShell:

```powershell
py -3.12 -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt
& ".\.venv\Scripts\python.exe" -m ledger demo
```

Use a new destination with `demo --output ".local/demo second run"` to repeat the walkthrough. The demo creates `.local/demo/ledger.sqlite3`, a summary, and minimized CSV reports under `.local/demo/`. On macOS or Linux, use `python3.12 -m venv .venv` and invoke `.venv/bin/python` for the remaining commands.

Open the reviewer interface:

```powershell
& ".\.venv\Scripts\python.exe" -m streamlit run ledger/ui.py
```

Open `http://127.0.0.1:8501`. The app uses the default demo ledger when present and otherwise opens `.local/ledger.sqlite3`. To select a different ledger, set `$env:LEDGER_DB = ".local/demo second run/ledger.sqlite3"` before launch. Use **Simulated alias** to switch between reviewer and viewer.

1. Choose scan 1 and expand **Accepted exceptions**. The lab assistant `campus-mover` transferred to Library on January 15. Library expects `library.catalog.edit`. The lab sponsor approved continued `lab.inventory.read` for the inventory handoff through the start of February 1 UTC.
2. Choose scan 2, filter by AR-02, and select the finding. The approval expires at exactly `2026-02-01T00:00:00Z`. The grant is still observed in `grants.csv:2`. Compare `memberships.csv:3`, `policy.csv:3`, and `exceptions.csv:2`. The fixed deadline keeps a handoff approval from becoming standing access. Extending the handoff would require a new documented approval window.
3. Choose scan 3 to see the finding resolve when the lab grant is absent from a later synthetic export. In scan 4 the grant returns. Expand **Review history** to see the February request preserved on episode 1 and the reopened occurrence on episode 2. On the latest scan, a reviewer can use **Request review** or **Record explanation** and must supply a reason.

| Demo scan (UTC) | Open | Newly resolved | Accepted exceptions |
| --- | ---: | ---: | ---: |
| Jan 20, handoff window | 3 | 0 | 1 |
| Feb 1, approval expiry | 5 | 0 | 0 |
| Mar 1, corrected export | 4 | 1 | 0 |
| Apr 1, grant appears again | 5 | 0 | 0 |

The second new finding at midnight on February 1 is the independent Student Services temporary grant expiry. The seeded larger example has 485 synthetic staff records, 486 grant rows, and 17 open findings. See [verification and interview notes](docs/evidence.md) for commands, source evidence, screenshots, and limits.

## Scan, inspect, and export

```powershell
& ".\.venv\Scripts\python.exe" -m ledger scan fixtures --at 2026-02-01T00:00:00Z
& ".\.venv\Scripts\python.exe" -m ledger review 1 --rule AR-02 --exceptions
& ".\.venv\Scripts\python.exe" -m ledger export 1 ".local/Audit report"
& ".\.venv\Scripts\python.exe" -m ledger rejections
```

These commands use the separate default ledger `.local/ledger.sqlite3`. Put `--db`, `--actor`, or `--config config.example.toml` before the subcommand. Run `python -m ledger --help` for `scans`, `history`, and `decide`. The demo ledger can be inspected with `--db .local/demo/ledger.sqlite3`.

## Design and limits

```mermaid
flowchart LR
    CSV["Five local CSV exports"] --> V["Validate and label source rows"]
    V -->|Rejected| R["Import diagnostics"]
    V -->|Valid| D["Evaluate at a fixed UTC instant"]
    D --> S["SQLite scan, policy and finding occurrences"]
    S --> U["CLI and local reviewer UI"]
    U --> E["Append-only review events"]
    U --> M["Minimized CSV reports"]
```

The five UTF-8 CSVs describe staff, dated department and role memberships, role permissions, observed grants, and bounded exceptions. Windows are start-inclusive and end-exclusive. The demo models one effective primary membership per person, with observed grant rows treated as present from their start while listed in the snapshot. A grant expiry triggers a check even when the entitlement export still shows the grant. Invalid identities, roles, and exception references reject the whole import with file and line diagnostics. Unrecognized or blank grant owners are reviewable evidence. The import reads every input and preserves original bytes.

| Rule | Finding | Can a valid exception suppress it? |
| --- | --- | --- |
| AR-01 | Grant observed outside the staff employment window | No |
| AR-02 | Grant outside the employed staff member's effective role | Yes, for one identity and permission |
| AR-03 | Observed temporary grant at or past expiry | No |
| AR-04 | Blank, unknown, or inactive grant owner | No |
| AR-05 | Grant pair permits creating and approving payments | No |

A valid AR-02 exception requires a reason, an effective window, and an independently eligible approver active both at the start and scan time. The finance rule flags the entitlement pair. A reviewer would need application controls and transaction logs to establish whether the same payment could actually be created and approved by one person.

An identical snapshot at the same instant reuses its scan ID. A changed snapshot must have a later evaluation timestamp. Each committed scan references a versioned policy document. SQLite links each stable finding to occurrences and uses an episode number for continuity. The latest decision is projected within its episode, and the UI shows earlier decisions in the history. The exports omit staff identifiers, evidence, approvers and review comments. Episode age is measured in whole days since the first occurrence of the current episode.

This demonstration uses selectable aliases, local file permissions and a localhost UI with telemetry disabled. Anyone with file access can alter the SQLite database. The app reads synthetic exports and records review events without connecting to entitlement systems. A finding indicates evidence for review. Stale HR exports, off-system role approvals, compensating payment controls, owner aliases, and incomplete snapshots can produce misleading results. Confirm effective dates, export coverage and freshness, ownership, and the relevant authorization or transaction record before closing a real review. No real-data accuracy or production security claims are made.

```powershell
& ".\.venv\Scripts\python.exe" -m ruff check .
& ".\.venv\Scripts\python.exe" -m ruff format --check .
& ".\.venv\Scripts\python.exe" -m pytest -q
& ".\.venv\Scripts\python.exe" -m build --no-isolation
```

