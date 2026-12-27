import sqlite3
from pathlib import Path

from streamlit.testing.v1 import AppTest
from test_ledger import FIXTURES

from ledger.demo import EXPIRY
from ledger.store import Ledger

UI = Path(__file__).resolve().parents[1] / "ledger" / "ui.py"


def test_empty_and_unreadable_ledger(monkeypatch, tmp_path):
    database = tmp_path / "review.db"
    monkeypatch.setenv("LEDGER_DB", str(database))
    app = AppTest.from_file(str(UI), default_timeout=20).run()
    assert len(app.exception) == 0
    assert "No scans yet" in app.info[0].value
    database.write_text("unreadable")
    app.run()
    assert len(app.exception) == 0
    assert "Unable to load the ledger" in app.error[0].value


def test_loading_wraps_query_and_failure(monkeypatch, tmp_path):
    import streamlit as st

    database = tmp_path / "review.db"
    monkeypatch.setenv("LEDGER_DB", str(database))
    seen = []
    spinner = st.spinner

    def observe(text):
        seen.append(text)
        return spinner(text)

    def locked(self):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(st, "spinner", observe)
    monkeypatch.setattr(Ledger, "scans", locked)
    app = AppTest.from_file(str(UI), default_timeout=20).run()
    assert seen == ["Loading scans…"]
    assert "database is locked" in app.error[0].value


def test_review_workflow(monkeypatch, tmp_path):
    database = tmp_path / "review.db"
    monkeypatch.setenv("LEDGER_DB", str(database))
    ledger = Ledger(database, "reviewer-demo")
    scan, _ = ledger.scan(FIXTURES, EXPIRY)
    app = AppTest.from_file(str(UI), default_timeout=20).run()
    assert len(app.exception) == 0
    assert len(app.dataframe[0].value) == 5
    next(widget for widget in app.selectbox if widget.label == "Rule").select("AR-02").run()
    assert len(app.dataframe[0].value) == 1
    assert "Exception: expired" in [text.value for text in app.text]
    app.text_area[0].set_value("Confirm transition evidence.")
    app.button[0].click().run()
    assert app.success[0].value == "Review action saved."
    assert ledger.review(scan, rule="AR-02")[0]["review_action"] == "request-review"
    app.selectbox[0].select("viewer-demo").run()
    assert not app.text_area
    next(widget for widget in app.selectbox if widget.label == "Rule").select("AR-05").run()
    next(widget for widget in app.selectbox if widget.label == "Department").select("library").run()
    assert "No findings match" in app.info[0].value
