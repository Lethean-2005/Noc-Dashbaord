"""Offline checks only: no staging, production, network or live source writes."""

import copy
import json
import uuid
from pathlib import Path
from types import SimpleNamespace
import pytest
from performance.safety import validate_config, CONFIRMATION, http_session
from performance.mssql_fixtures import cleanup, validate_run, alarm_id, checked_values
from performance.verify_updates import AlarmRows, crc_oracle
from performance.report import build


@pytest.fixture
def config(monkeypatch):
    value = json.loads((Path(__file__).parents[1] / "performance/staging.example.json").read_text())
    value["safety"]["databases_isolated"] = True
    monkeypatch.setenv("NOC_PERF_CONFIRM_STAGING", CONFIRMATION)
    monkeypatch.setenv("NOC_PERF_BASE_URL", value["base_url"])
    return value


def test_confirmation_and_isolation_required(config, monkeypatch):
    assert validate_config(config) is config
    monkeypatch.delenv("NOC_PERF_CONFIRM_STAGING")
    with pytest.raises(ValueError):
        validate_config(config)
    monkeypatch.setenv("NOC_PERF_CONFIRM_STAGING", CONFIRMATION)
    config["safety"]["databases_isolated"] = False
    with pytest.raises(ValueError):
        validate_config(config)


@pytest.mark.parametrize("host", ["172.16.8.145", "172.16.101.185"])
def test_known_production_cannot_be_allowlisted(config, monkeypatch, host):
    config["base_url"] = "http://" + host + ":5000"
    config["safety"]["allowed_hosts"] = [host]
    monkeypatch.setenv("NOC_PERF_BASE_URL", config["base_url"])
    with pytest.raises(ValueError):
        validate_config(config)


def test_production_dns_alias_is_blocked(config, monkeypatch):
    monkeypatch.setattr("socket.getaddrinfo", lambda *a: [(2, 1, 6, "", ("172.16.8.145", 5000))])
    with pytest.raises(ValueError):
        validate_config(config, resolve=True)


@pytest.mark.parametrize("path", ["//production/", "http://production/", "/\\production"])
def test_endpoint_cannot_escape_origin(config, path):
    config["endpoints"][0]["path"] = path
    with pytest.raises(ValueError):
        validate_config(config)


def test_cookie_jar_can_receive_updated_session_cookies(monkeypatch):
    monkeypatch.setenv("NOC_PERF_COOKIE", "session=old; proxy=test")
    with http_session() as session:
        assert "Cookie" not in session.headers
        assert session.cookies.get("session") == "old"
        session.cookies.set("session", "new")
        assert session.cookies.get("session") == "new"


def run_for(config):
    identity = uuid.uuid4()
    return {
        "run_id": str(identity),
        "marker": "NOC_PERF_" + identity.hex,
        "base_url": config["base_url"],
        "database": config["mssql"]["expected_database"],
        "host": config["mssql"]["expected_host"],
        "ip": "198.18.1.2",
        "pop_code": "P1234",
    }


def test_manifest_and_ids_cannot_cross_runs(config):
    run = run_for(config)
    validate_run(config, run)
    assert alarm_id(run, 0) == alarm_id(run, 0)
    assert alarm_id(run, 0) != alarm_id(run_for(config), 0)
    changed = copy.deepcopy(run)
    changed["database"] = "production"
    with pytest.raises(ValueError):
        validate_run(config, changed)


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params):
        self.conn.sql.append((sql, params))

    def fetchone(self):
        return (self.conn.counts.pop(0),)


class FakeConnection:
    def __init__(self, counts):
        self.counts = counts
        self.sql = []
        self.committed = False

    def cursor(self, **kwargs):
        return FakeCursor(self)

    def commit(self):
        self.committed = True


def test_cleanup_defaults_to_read_only_count(config, tmp_path):
    run = run_for(config)
    path = tmp_path / "run.json"
    path.write_text(json.dumps(run))
    conn = FakeConnection([5])
    cleanup(config, conn, path)
    assert len(conn.sql) == 1 and conn.sql[0][0].startswith("SELECT")
    assert not conn.committed


def test_cleanup_only_deletes_exact_tagged_fixture(config, tmp_path, monkeypatch):
    monkeypatch.setenv("NOC_PERF_ALLOW_WRITES", "TEST_DATA_ONLY")
    run = run_for(config)
    path = tmp_path / "run.json"
    path.write_text(json.dumps(run))
    conn = FakeConnection([5, 0, 0])
    cleanup(config, conn, path, True)
    deletes = [(sql, args) for sql, args in conn.sql if sql.startswith("DELETE")]
    assert len(deletes) == 3 and conn.committed
    assert "DeviceName=%s AND IPAddress=%s" in deletes[0][0]
    assert deletes[0][1] == (run["marker"], run["ip"])
    assert all(" WHERE " in sql for sql, args in deletes)


def test_cleanup_refuses_inventory_shared_with_other_records(config, tmp_path, monkeypatch):
    monkeypatch.setenv("NOC_PERF_ALLOW_WRITES", "TEST_DATA_ONLY")
    run = run_for(config)
    path = tmp_path / "run.json"
    path.write_text(json.dumps(run))
    conn = FakeConnection([5, 1])
    with pytest.raises(ValueError):
        cleanup(config, conn, path, True)
    assert not conn.committed and not any(sql.startswith("DELETE") for sql, args in conn.sql)


def test_required_native_columns_fail_before_insertion():
    col = {
        "is_nullable": False,
        "is_identity": False,
        "is_computed": False,
        "default_object_id": 0,
        "type_name": "varchar",
        "max_length": 5,
    }
    with pytest.raises(ValueError):
        checked_values({"CODE": col}, {})
    with pytest.raises(ValueError):
        checked_values({"CODE": col}, {"CODE": "too-long"})
    assert checked_values({"CODE": col}, {"CODE": "P1234"}) == {"CODE": "P1234"}


def test_html_ids_are_counted_per_row_not_per_action_button():
    rows = AlarmRows()
    rows.feed(
        '<table><tr><td><button data-id="ABC"></button><button data-id="ABC"></button></td></tr></table>'
    )
    assert rows.ids == {"abc": 1}
    rows.feed('<table><tr><td><button data-id="ABC"></button></td></tr></table>')
    assert rows.ids["abc"] == 2


def test_count_oracle_counts_distinct_pops_not_alarm_rows():
    records = [
        {"pop_name": "A", "pop_code": "1"},
        {"pop_name": "A", "pop_code": "1"},
        {"pop_name": "B", "pop_code": "2"},
        {"pop_name": None, "pop_code": None},
    ]

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, *args):
            pass

        def fetchall(self):
            return records

    assert crc_oracle(SimpleNamespace(cursor=lambda **kwargs: Cursor())) == 3


def test_report_uses_measured_metrics_and_does_not_invent_missing_p95():
    summary = {
        "noc": {
            "test_type": "load",
            "normal_users": 20,
            "endpoints": ["summary"],
            "stress_targets": [],
        },
        "metrics": {
            "endpoint_summary": {"values": {"p(95)": 450}},
            "errors_summary": {"values": {"rate": 0}},
            "requests_summary": {"values": {"rate": 2, "count": 600}},
        },
    }
    rows, stages = build(summary)
    assert rows[0]["p95_ms"] == 450 and rows[0]["users_or_ramp_max"] == 20
    assert rows[0]["requests_per_second"] == 2 and not stages
    summary["metrics"].pop("endpoint_summary")
    assert build(summary)[0][0]["p95_ms"] is None


def test_real_flask_html_adapter_sees_cache_update_without_source_access(app, client):
    from app.repositories.alarm.alarm_cache_repository import AlarmCacheRepository
    from app.services.alarm.alarm_sync_service import AlarmSyncService

    repo = AlarmCacheRepository()

    def save(count):
        repo.replace_all(
            "tct_alarm_cache",
            [
                AlarmSyncService._normalize(
                    {
                        "ID": str(uuid.UUID(int=i + 1)),
                        "AlarmName": "TCT_CRC",
                        "alarm_type": "crc",
                        "IPAddress": "198.18.1." + str(i + 1),
                        "pop_name": "PERF" + str(i),
                        "pop_code": "P" + str(i),
                    },
                    "alarm_type",
                )
                for i in range(count)
            ],
        )

    save(1)
    assert 'data-badge-key="tct_crc"' in client.get("/dashboard/live-badges").text
    save(2)
    html = client.get(
        "/drilldown?scope=IP%20Telcotech%2FCellcard&type=CRC&label=CRC&title=CRC"
    ).text
    rows = AlarmRows()
    rows.feed(html)
    assert len(rows.ids) == 2 and set(rows.ids.values()) == {1}
