"""Source reads must release their connections on success and failure."""

import pytest
from sqlalchemy import event
from app.database import connection as module
from app.extensions import db


def test_source_read_releases_connection_and_does_not_open_orm_transaction(app, monkeypatch):
    db.session.remove()
    checked_in = []
    def listener(*args):
        checked_in.append(True)
    event.listen(db.engine, "checkin", listener)
    monkeypatch.setattr(module, "load_queries", lambda domain: {"read": "SELECT :value AS value"})
    try:
        assert module.run_read_query("test", "read", value=12) == [{"value": 12}]
        assert checked_in == [True]
        assert not db.session().in_transaction()
    finally:
        event.remove(db.engine, "checkin", listener)


def test_failed_source_read_returns_connection_and_next_read_recovers(app, monkeypatch):
    db.session.remove()
    checked_in = []
    def listener(*args):
        checked_in.append(True)
    event.listen(db.engine, "checkin", listener)
    monkeypatch.setattr(module, "load_queries", lambda domain: {
        "bad": "SELECT * FROM nonexistent_source_test_table",
        "ok": "SELECT 1 AS value",
    })
    try:
        with pytest.raises(Exception):
            module.run_read_query("test", "bad")
        assert checked_in == [True]
        assert module.run_read_query("test", "ok") == [{"value": 1}]
        assert checked_in == [True, True]
        assert not db.session().in_transaction()
    finally:
        event.remove(db.engine, "checkin", listener)
