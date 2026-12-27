# Verification and interview walkthrough

Commands run with Python 3.12 on Windows. Run them from the repository root using the setup in the [README](../README.md). All counts below come from synthetic data.

| Input | Command or action | Expected behavior | Observed result | Output |
| --- | --- | --- | --- | --- |
| Five baseline CSVs and hand-authored expected cases | `python -m pytest -q` | Match expected rules and physical source rows before and at expiry | Both profiles matched. Transfer evidence was `grants.csv:2`; approval became expired at equality. | [Expected cases](../fixtures/expected.json), [tests](../tests/test_ledger.py) |
| Baseline snapshots and a generated March export | `python -m ledger demo` | Record four scans and reuse the February scan on an identical replay | 3 → 5 → 4 → 5 open findings. February replay reused scan 2. | [Run summary](evidence/demo-summary.txt), [January](evidence/before-by-rule.csv), [February](evidence/expired-by-rule.csv), [March](evidence/corrected-by-rule.csv), [April](evidence/reopened-by-rule.csv) |
| February synthetic findings and review events | `python -m ledger --db .local/demo/ledger.sqlite3 export 2 ".local/audit"` | Export status and rule counts without identity, aliases, or reviewer reasons | Five detail rows and a breakdown across all five rules. Tests also exercised escaping formula-like values. | [Minimized detail](evidence/expired-findings.csv), [breakdown](evidence/expired-by-rule.csv) |
| Malformed or ambiguous copies of the fixtures | `python -m pytest -q -k rejected_snapshots` | Reject complete import and keep error line, prior scan, and input bytes | Nine examples exercised duplicate records, bad references, bad timestamps, shape errors, and overlapping windows. | `rejected_imports` in each temporary test ledger, visible using `python -m ledger rejections` on an affected ledger |
| Fixed-seed additional staff and grants | `python -m ledger demo` | Reproduce counts from independently authored expectations | 485 staff, 486 grants, 17 findings including 13 AR-04. | [Large breakdown](evidence/large-by-rule.csv), generated `.local/demo/large-input/` |
| Empty, blocked, corrupt, and populated local ledgers | `python -m pytest -q tests/test_ui.py` | Empty and failure messages, loading wrapper, working filters and role-based controls | AppTest covered all four states, a successful review action, and absence of the form for the viewer. | [UI tests](../tests/test_ui.py) |
| Demo ledger in local headless Chrome | `python -m streamlit run ledger/ui.py`, then Tab, arrow keys, and Enter | Reach the scan selector and open AR-02 by keyboard. Keep narrow overflow within the grid. | Keyboard selected scan 2 and AR-02. At 390 px, the page matched the viewport width and the exception evidence wrapped. | [Desktop screenshot](evidence/review-desktop.png), [390 px screenshot](evidence/review-narrow.png) |
| Project source and pinned requirements | `python -m ruff check .`, `python -m ruff format --check .`, `python -m pytest -q`, and `python -m build --no-isolation` | Clean formatting, passing tests, source and wheel packages | Final checks passed on Windows. The GitHub Actions matrix also specifies Ubuntu. | `dist/access_review_ledger-1.0.0.tar.gz` and `dist/access_review_ledger-1.0.0-py3-none-any.whl` generated locally |

## Cybersecurity Intern

Open scan 1 and read the permitted exception for the transfer. In scan 2 follow AR-02 from the rule text to the evidence panel. `grants.csv:2` shows that the lab grant is still observed. `memberships.csv:3` places the person in the library since January 15, and `policy.csv:3` permits catalog editing for that role. `exceptions.csv:2` contains the expiry, approver, and inventory handoff reason. January's decision allowed one permission for one identity to complete a named task. February's finding asks a reviewer to verify whether the handoff still justifies the grant. Compare the two detailed views and identify which evidence stayed the same.

Possible resume bullets:

- Built an offline Python and SQLite access-review ledger that traced five policy checks to source CSV rows and generated minimized audit reports.
- Validated expiry, transfer, separation-of-duties and recurrence scenarios with pytest, including a seeded synthetic dataset of 486 entitlement records that yielded 17 review findings.

## Make the transfer your own

Edit [memberships.csv](../fixtures/memberships.csv) lines 2–3 to change the old and new assignments, keeping the previous end and next start at the same UTC instant. Align the role/permission rows in [policy.csv](../fixtures/policy.csv), and adjust [grants.csv](../fixtures/grants.csv) and [exceptions.csv](../fixtures/exceptions.csv) so that the old permission is still observed and only that permission is excepted. Use an eligible sponsor from [staff.csv](../fixtures/staff.csv), a concrete handoff reason, and an expiry tied to the handoff deadline. For an alternate demo, also update the old identity/permission pair removed by `corrected_snapshot()` and align the demo clock in [demo.py](../ledger/demo.py). Update the hand-authored expected data and the explicit boundary assertions for your new scenario. Run `python -m pytest -q` and `python -m ledger demo --output .local/my-transfer`. Check one second before expiry and at expiry. A documented deadline ensures an unfinished handoff prompts a fresh decision.

## How would you preserve review history if a finding disappears and returns a month later?

“I'd keep one finding ID derived from the rule, identity, and permission or conflict pair. I would keep a separate occurrence per scan. In my demo, the February event asks for review of the lab grant on episode 1. In March the grant is absent, so I append a resolved occurrence with a reference to the last observed scan. In April the same grant returns, so the same finding ID gets a reopened occurrence on episode 2. The February event still shows its alias, timestamp, reason, and original episode. The new episode starts with no inherited acknowledgement, so a reviewer considers the current evidence. For a continuously open finding, the explanation carries forward because the episode stays the same. Rerunning the same snapshot and timestamp reuses its scan and leaves history intact.”

To demonstrate this, select **AR-02** in scans 2, 3, and 4 and expand **Review history**. Alternatively, get the ID from `python -m ledger --db .local/demo/ledger.sqlite3 review 2 --rule AR-02` and pass it to `python -m ledger --db .local/demo/ledger.sqlite3 history <finding-id>`. The synthetic records let you show exactly how older evidence and decisions remain available without clearing the current finding.

