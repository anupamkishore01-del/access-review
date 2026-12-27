"""Local Streamlit review surface. Imports and CLI exports use python -m ledger."""

import os
import sqlite3
from pathlib import Path

import streamlit as st

from ledger.inputs import DEPARTMENTS
from ledger.policy import RULES
from ledger.report import STATUSES
from ledger.store import ACTIONS, ACTORS, Ledger


def describe(row):
    return f"{row['rule']} · {row['identity']} · {row['subject']}"


def show_evidence(row):
    st.subheader(describe(row))
    st.write(row["policy"])
    if "last_observed_scan" in row:
        st.info(
            f"Resolved in this scan. The evidence below is from scan {row['last_observed_scan']}."
        )
    st.text("Observed: " + (", ".join(row["observed"]) or "None"))
    st.text("Expected: " + (", ".join(row["expected"]) or "None"))
    st.text(
        "Grant evidence: " + ", ".join(f"{item['source']}:{item['line']}" for item in row["source"])
    )
    st.text("Exception: " + row["exception_status"])
    if row["exception"]:
        approval = row["exception"]
        st.text(
            f"{approval['source']}:{approval['line']} · {approval['approver']} · ends {approval['expires']}"
        )
        st.text(approval["reason"])
    if "resolution_exception" in row:
        approval = row["resolution_exception"]["exception"]
        st.text(f"Resolution on valid exception from {approval['source']}:{approval['line']}")
    with st.expander("Source rows"):
        for source in [
            *row["source"],
            row["membership"],
            *row.get("role_policy", []),
            row["staff"],
        ]:
            if source:
                st.text(f"{source['source']}:{source['line']}")
                st.json(source)


def show_review(ledger, scan_id, rows, can_review):
    if not rows:
        st.info("No findings match these filters.")
        return
    st.dataframe(
        [
            {
                "Rule": row["rule"],
                "Department": row["department"],
                "Status": row["status"].title(),
                "Age (days)": row["age_days"],
                "Review": ACTIONS.get(row["review_action"], ""),
            }
            for row in rows
        ],
        hide_index=True,
        use_container_width=True,
    )
    by_id = {row["id"]: row for row in rows}
    finding_id = st.selectbox("Finding", by_id, format_func=lambda key: describe(by_id[key]))
    row = by_id[finding_id]
    show_evidence(row)
    occurrences, decisions = ledger.history(finding_id)
    with st.expander("Review history"):
        for occurrence in occurrences:
            st.text(
                f"{occurrence['as_of']} · {occurrence['status']} · episode {occurrence['episode']}"
            )
        if not decisions:
            st.write("No review actions recorded.")
        for decision in decisions:
            st.text(f"{decision['at']} · {decision['reviewer']} · episode {decision['episode']}")
            st.text(f"{ACTIONS[decision['action']]}: {decision['reason']}")
    if can_review and row["status"] != "resolved":
        with st.form(f"decision-{scan_id}-{finding_id}", clear_on_submit=True):
            action = st.selectbox("Review action", ACTIONS, format_func=ACTIONS.get)
            reason = st.text_area("Reason", max_chars=2000)
            submitted = st.form_submit_button("Save review action")
        if submitted:
            try:
                ledger.decide(scan_id, finding_id, action, reason)
            except (ValueError, PermissionError, sqlite3.Error) as error:
                st.error(str(error))
            else:
                st.session_state["decision_saved"] = True
                st.rerun()


def app():
    st.set_page_config(page_title="Access Review Ledger", layout="centered")
    st.title("Access Review Ledger")
    st.caption("Synthetic college entitlement review")
    demo_database = Path(".local/demo/ledger.sqlite3")
    database = os.environ.get(
        "LEDGER_DB",
        str(demo_database if demo_database.is_file() else Path(".local/ledger.sqlite3")),
    )
    actor = st.selectbox("Simulated alias", ACTORS)
    ledger = Ledger(database, actor)
    try:
        with st.spinner("Loading scans…"):
            scans = ledger.scans()
        if not scans:
            st.info("No scans yet. Run the demo or import a CSV snapshot with the CLI.")
            return
        if st.session_state.pop("decision_saved", False):
            st.success("Review action saved.")
        options = {row["id"]: row for row in scans}
        scan_id = st.selectbox(
            "Scan", options, format_func=lambda key: f"{options[key]['as_of']} · Scan {key}"
        )
        st.caption(f"Policy version {options[scan_id]['policy_id'][:12]}")
        with st.expander("Filter findings"):
            rule = st.selectbox("Rule", ["Any", *RULES])
            department = st.selectbox("Department", ["Any", *sorted(DEPARTMENTS)])
            status = st.selectbox("Status", ["Any", *STATUSES])
            age = st.number_input("Minimum episode age in days", min_value=0, value=0)
        with st.spinner("Loading findings…"):
            rows = ledger.review(
                scan_id,
                rule=None if rule == "Any" else rule,
                department=None if department == "Any" else department,
                status=None if status == "Any" else status,
                minimum_age=age,
            )
            accepted = ledger.accepted(scan_id)
        st.subheader("Findings")
        st.caption(f"{len(rows)} matching · {len(accepted)} accepted exceptions in this scan")
        show_review(
            ledger, scan_id, rows, ACTORS[actor] == "reviewer" and scan_id == scans[0]["id"]
        )
        if accepted:
            with st.expander("Accepted exceptions"):
                for row in accepted:
                    show_evidence(row)
    except (OSError, ValueError, sqlite3.Error) as error:
        st.error(f"Unable to load the ledger. Check the local database path and retry. {error}")


app()
