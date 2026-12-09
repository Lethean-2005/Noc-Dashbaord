"""POP outage impact totals, additive migration and drilldown/export regressions."""

import csv
import io

import pytest

from app.database.cache import get_cache_conn, init_cache_db
from app.repositories.alarm.alarm_cache_repository import AlarmCacheRepository
from app.services.alarm.alarm_service import AlarmService
from app.services.alarm.alarm_sync_service import AlarmSyncService
from app.services.alarm.pop_impact import combine_pop_outages, impact_value


def event(pop="P1", subscribers=100, enterprise=2, event_id="EVENT-1", **extra):
    result = {
        "id": event_id,
        "alarm": "POP/PON DOWN",
        "alarm_name": "POP/PON DOWN",
        "device_name": "TEST-DEVICE",
        "ip_address": "192.0.2.1",
        "pop_code": pop,
        "pop_name": "POP " + pop,
        "pro_owner": "Telcotech",
        "down_time": "2026-12-02 08:00:00",
        "subscriber_impact": subscribers,
        "enterprise_impact": enterprise,
    }
    result.update(extra)
    return result


def test_one_pop_uses_its_own_impact():
    result = combine_pop_outages([event()])
    assert len(result) == 1
    assert result[0]["subscriber_impact"] == 100
    assert result[0]["enterprise_impact"] == 2
    assert result[0]["affected_pop_count"] == 1


def test_multiple_pops_sum_once_despite_duplicate_joins():
    first = event()
    result = combine_pop_outages([first, dict(first), event("P2", 40, 3), event("p2", 40, 3)])
    assert len(result) == 1
    assert result[0]["subscriber_impact"] == 140
    assert result[0]["enterprise_impact"] == 5
    assert result[0]["affected_pop_count"] == 2
    assert first["subscriber_impact"] == 100


def test_same_device_separate_outages_are_not_merged():
    result = combine_pop_outages([event(), event(event_id="EVENT-2")])
    assert len(result) == 2
    assert [r["subscriber_impact"] for r in result] == [100, 100]


def test_different_alarm_types_remain_separate():
    result = combine_pop_outages(
        [event(), event(alarm_name="POP/PON POWER", alarm="POP/PON POWER")]
    )
    assert len(result) == 2


def test_missing_values_are_not_reported_as_zero_or_partial_sum():
    result = combine_pop_outages([event(), event("P2", None, 3)])[0]
    assert result["subscriber_impact"] is None
    assert result["enterprise_impact"] == 5


def test_conflicting_duplicate_impact_is_unknown_not_arbitrary_maximum():
    result = combine_pop_outages([event(), event(subscribers=200)])[0]
    assert result["subscriber_impact"] is None
    assert result["enterprise_impact"] == 2


def test_zero_is_preserved():
    result = combine_pop_outages([event(subscribers=0, enterprise=0)])[0]
    assert result["subscriber_impact"] == 0
    assert result["enterprise_impact"] == 0


@pytest.mark.parametrize("value", [-1, "", "bad", float("inf"), float("nan"), True, 1.5])
def test_invalid_impact_is_unknown(value):
    assert impact_value(value) is None


def test_large_total_does_not_overflow_smallint():
    result = combine_pop_outages([event("P1", 32767, 32767), event("P2", 32767, 32767)])[0]
    assert result["subscriber_impact"] == 65534
    assert result["enterprise_impact"] == 65534


def test_normalization_caches_source_values_including_zero():
    row = AlarmSyncService._normalize({"Subscribers": 0, "Enterprise": 7}, "AlarmName")
    assert row["subscriber_impact"] == 0
    assert row["enterprise_impact"] == 7
    assert AlarmSyncService._normalize({}, "AlarmName")["subscriber_impact"] is None


def _seed(rows):
    values = [{column: row.get(column) for column in AlarmCacheRepository.columns} for row in rows]
    AlarmCacheRepository().replace_all("isp_pop_alarm_cache", values)


def test_drilldown_and_csv_share_one_outage_total(client, app):
    _seed([event(), event(), event("P2", 40, 3)])
    service = AlarmService()
    counts = service.get_isp_pop_counts()
    assert counts["POP/PON DOWN"] == 2  # Card still counts affected POPs.
    details = service.get_isp_pop_details()
    assert len(details) == 1 and details[0]["subscriber_impact"] == 140
    response = client.get("/drilldown?scope=ISP+POP&type=POP%2FPON+DOWN")
    assert response.status_code == 200
    assert b"Subscribers" in response.data and b"Enterprise" in response.data
    assert b">140<" in response.data and b">5<" in response.data
    response = client.get("/drilldown/download?scope=ISP+POP&type=POP%2FPON+DOWN")
    assert response.status_code == 200
    text = response.get_data(as_text=True).lstrip("\ufeff")
    exported = list(csv.DictReader(io.StringIO(text)))
    assert len(exported) == 1
    assert exported[0]["Subscribers"] == "140"
    assert exported[0]["Enterprise"] == "5"


def test_legacy_alarm_cache_is_upgraded_without_losing_rows(app):
    conn = get_cache_conn()
    try:
        definitions = ", ".join(
            f"{column} TEXT"
            for column in AlarmCacheRepository.columns
            if column not in {"subscriber_impact", "enterprise_impact"}
        )
        conn.execute("DROP TABLE isp_pop_alarm_cache")
        conn.execute(f"CREATE TABLE isp_pop_alarm_cache ({definitions})")
        conn.execute("INSERT INTO isp_pop_alarm_cache(id,note) VALUES ('KEEP','Saved note')")
        conn.commit()
    finally:
        conn.close()
    init_cache_db()
    rows = AlarmCacheRepository().fetch_all("isp_pop_alarm_cache")
    assert len(rows) == 1 and rows[0]["id"] == "KEEP" and rows[0]["note"] == "Saved note"
    assert rows[0]["subscriber_impact"] is None and rows[0]["enterprise_impact"] is None


@pytest.mark.parametrize(
    "source,scope,prefix",
    [
        ("eze", "EZE", "EZE"),
        ("tct", "IP Telcotech/Cellcard", "TCT"),
    ],
)
@pytest.mark.parametrize("alarm_type", ["PORT", "CRC", "CPU"])
@pytest.mark.parametrize("subscribers,enterprise", [(321, 12), (0, 0), (None, None)])
def test_ip_drilldowns_and_csv_display_device_totals(
    app,
    client,
    source,
    scope,
    prefix,
    alarm_type,
    subscribers,
    enterprise,
):
    from urllib.parse import urlencode

    kind = alarm_type if source == "eze" else alarm_type.lower()
    row = AlarmSyncService._normalize(
        {
            "ID": "IP-EVENT-1",
            "AlarmName": prefix + "_" + alarm_type,
            "alarm_type": kind,
            "DeviceName": "DEVICE-TEST",
            "IPAddress": "192.0.2.10",
            "pop_name": "POP TEST",
            "pop_code": "P1",
            "INTERFACE": "PORT-TEST",
            "DownTime": "2026-12-03 08:00:00",
            "Subscribers": subscribers,
            "Enterprise": enterprise,
        },
        "alarm_type",
    )
    AlarmCacheRepository().replace_all(source + "_alarm_cache", [row])
    query = urlencode({"scope": scope, "type": kind})
    response = client.get("/drilldown?" + query)
    assert response.status_code == 200
    assert b">Subscribers</th>" in response.data and b">Enterprise</th>" in response.data
    if subscribers is not None:
        assert f">{subscribers}</td>".encode() in response.data
    else:
        assert b"Unavailable or conflicting source data" in response.data
    exported = client.get("/drilldown/download?" + query)
    assert exported.status_code == 200
    rows = list(csv.DictReader(io.StringIO(exported.get_data(as_text=True).lstrip("\ufeff"))))
    assert len(rows) == 1
    assert rows[0]["Subscribers"] == (str(subscribers) if subscribers is not None else "")
    assert rows[0]["Enterprise"] == (str(enterprise) if enterprise is not None else "")
    counts = AlarmService().get_eze_counts() if source == "eze" else AlarmService().get_tct_counts()
    assert counts[kind] == 1


def test_all_active_ip_queries_select_source_device_totals():
    from app.database.sql_loader import load_queries

    queries = load_queries("alarms")
    for name in ("isp_pop_alarm_cache", "eze_alarm_cache", "tct_alarm_cache"):
        alias = "totals" if name == "isp_pop_alarm_cache" else "isp"
        assert f"{alias}.Subscribers AS Subscribers" in queries[name]
        assert f"{alias}.Enterprise AS Enterprise" in queries[name]


@pytest.mark.parametrize("alarm", ["EZE_NODE", "TCT_NODE"])
def test_node_sums_distinct_pops_for_one_alarm_and_ip(alarm):
    from app.services.alarm.pop_impact import combine_device_down_outages

    first = event(alarm_name=alarm)
    second = event("P2", 40, 3, alarm_name=alarm)
    separate_ip = event(alarm_name=alarm, ip_address="192.0.2.2")
    port = event(alarm_name="TCT_PORT")
    rows = combine_device_down_outages([first, dict(first), port, second, separate_ip])
    assert len(rows) == 3
    assert rows[0]["subscriber_impact"] == 140 and rows[0]["enterprise_impact"] == 5
    assert rows[1] is port
    assert rows[2]["subscriber_impact"] == 100


def test_pop_sql_sums_unique_inventory_ips_not_just_alarming_ip():
    import sqlite3
    from app.database.sql_loader import load_queries

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("ATTACH DATABASE ':memory:' AS noc")
        conn.execute(
            "CREATE TABLE noc.TBL_ISPDEV(CODE TEXT, IP TEXT, Subscribers INT, Enterprise INT, IS_REMOVED INT)"
        )
        conn.executemany(
            "INSERT INTO noc.TBL_ISPDEV VALUES(?,?,?,?,?)",
            [
                ("POP-A", "192.0.2.1", 0, 0, 0),
                ("POP-A", "192.0.2.2", 8, 5, 0),
                ("POP-A", "192.0.2.2", 8, 5, 0),
                ("POP-A", "192.0.2.3", 0, None, 0),
                ("POP-A", "192.0.2.4", 0, 0, 0),
                ("POP-A", "192.0.2.5", 100, 100, 1),
                ("POP-B", "192.0.2.6", None, None, 0),
                ("POP-C", "192.0.2.7", 2, 1, 0),
                ("POP-C", "192.0.2.7", 3, 1, 0),
            ],
        )
        sql = load_queries("alarms")["isp_pop_alarm_cache"]
        ctes = sql[sql.index("WITH DeviceCounts") : sql.index("SELECT p.ID")]
        totals = {r["CODE"]: dict(r) for r in conn.execute(ctes + "SELECT * FROM PopCounts")}
        assert totals["POP-A"]["Subscribers"] == 8
        assert totals["POP-A"]["Enterprise"] == 5
        assert totals["POP-B"]["Subscribers"] is None
        assert totals["POP-B"]["Enterprise"] is None
        assert totals["POP-C"]["Subscribers"] is None
        assert totals["POP-C"]["Enterprise"] == 1
    finally:
        conn.close()


@pytest.mark.parametrize("source,prefix", [("eze", "EZE"), ("tct", "TCT")])
def test_node_service_combines_pops_but_preserves_badge_site_counts(app, source, prefix):
    kind = "NODE" if source == "eze" else "node"
    rows = [
        event(alarm=kind, alarm_name=prefix + "_NODE"),
        event(alarm=kind, alarm_name=prefix + "_NODE"),
        event("P2", 40, 3, alarm=kind, alarm_name=prefix + "_NODE"),
    ]
    values = [{column: row.get(column) for column in AlarmCacheRepository.columns} for row in rows]
    AlarmCacheRepository().replace_all(source + "_alarm_cache", values)
    service = AlarmService()
    details = service.get_eze_details() if source == "eze" else service.get_tct_details()
    assert len(details) == 1
    assert details[0]["subscriber_impact"] == 140
    assert details[0]["enterprise_impact"] == 5
    if source == "tct":
        assert service.get_tct_counts()["node"] == 2
