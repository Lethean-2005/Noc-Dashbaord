"""Count-only projections must preserve every badge definition and fresh commits."""

from app.repositories.dashboard.badge_cache_repository import BadgeCacheRepository
from app.repositories.site.site_cache_repository import SiteCacheRepository
from app.repositories.site.site_technology_cache_repository import SiteTechnologyCacheRepository
from app.repositories.ape_alarm.ape_alarm_cache_repository import ApeAlarmCacheRepository
from app.repositories.vip.vip_alarm_cache_repository import VipAlarmCacheRepository
from app.repositories.incident.incident_status_cache_repository import IncidentStatusCacheRepository
from app.repositories.incwo.incwo_status_cache_repository import IncWoStatusCacheRepository
from app.repositories.incwo.incwo_all_resolved_cache_repository import (
    IncWoAllResolvedCacheRepository,
)
from app.repositories.mentor.mentor_site_repository import MentorSiteRepository
from app.services import dashboard_live_service as services


def reference_context():
    """Original full-row read path, retained only as a correctness/measurement reference."""
    alarm = services.AlarmService()
    incident = services.IncidentService()
    incwo = services.IncWoService()
    site = SiteCacheRepository()
    ape = ApeAlarmCacheRepository()
    shared = dict(ape_alarm_cache_repository=ape, site_cache_repository=site)
    incident_rows = incident.get_incident_status_rows()
    return dict(
        isp_pop_counts=alarm.get_isp_pop_counts(),
        eze_counts=alarm.get_eze_counts(),
        tct_counts=alarm.get_tct_counts(),
        incident_counts=incident.get_incident_counts(rows=incident_rows),
        incwo_counts=incwo.get_incwo_counts(),
        incwo_all_resolved_count=incwo.get_all_resolved_count(),
        vip_site_counts=services.VipAlarmService(site_cache_repository=site).get_counts(),
        mentor_site_counts=services.MentorSiteService(**shared).get_counts(),
        ran_main_ac_alarm_counts=services.RanMainAcAlarmService(**shared).get_counts(),
        ran_site_down_counts=services.RanSiteDownService(**shared).get_counts(),
        ran_tech_down_counts=services.RanTechDownService(**shared).get_counts(),
        ran_voltage_counts=services.RanVoltageService(**shared).get_counts(),
    )


def fill(repo, table, rows):
    repo.replace_all(table, [{column: row.get(column) for column in repo.columns} for row in rows])


def seed_mixed_counts():
    fill(
        SiteCacheRepository(),
        "site_cache",
        [
            dict(id=1, standard_code="1000", site_grade="Diamond", hub_site="hub-router"),
            dict(id=2, standard_code="1001", site_grade="Gold"),
            dict(id=3, standard_code="1002", site_grade="Diamond"),
            dict(id=4, standard_code="1003", site_grade="Silver"),
        ],
    )
    fill(
        SiteTechnologyCacheRepository(),
        "site_technology_cache",
        [
            dict(site_code=code, technology=tech)
            for code in ("1000", "1001")
            for tech in ("2g", "4g")
        ],
    )
    events = [
        ("1000", "NE Is Disconnected"),
        ("1001", "eNodeB is out of service"),
        ("1002", "Main Failure"),
        ("1002", "Main Failure"),
        ("1003", "High DC Voltage"),
        ("1003", "Low DC Voltage"),
        ("1001", "Door Alarm"),
    ]
    alarms = [
        dict(
            alarm_numeric_id=i,
            site_code=code,
            event_name=name,
            additional_info="",
            occurred_at="2026-12-07 08:00:00",
        )
        for i, (code, name) in enumerate(events)
    ]
    fill(ApeAlarmCacheRepository(), "ape_alarm", alarms)
    fill(
        VipAlarmCacheRepository(),
        "vip_alarm",
        [r for r in alarms if r["site_code"] in ("1000", "1001")],
    )
    MentorSiteRepository().add_many(["1000", "1002"], "Manual")
    fill(
        IncidentStatusCacheRepository(),
        "incident_by_status",
        [
            dict(
                incident_id="I1",
                site_code=code,
                incident_status="New",
                category="Site Down",
                overdue="No",
            )
            for code in ("1000", "1001")
        ]
        + [
            dict(
                incident_id="I2",
                site_code="1002",
                incident_status="In Progress",
                category="Power",
                overdue="Yes",
            )
        ],
    )
    fill(
        IncWoStatusCacheRepository(),
        "inc_wo_by_status",
        [
            dict(
                wo_id="W1",
                wo_status="Assigned",
                incident_status="New",
                incident_category="Site Down",
                overdue="Yes",
                support_level="L2 On-Site",
            ),
            dict(
                wo_id="W2",
                wo_status="Resolved",
                incident_status="In Progress",
                incident_category="Power",
                overdue="No",
            ),
            dict(
                wo_id="W3",
                wo_status="In Progress",
                incident_status="Resolved",
                incident_category="Customer Complaint",
                overdue="Yes",
                support_level="L3 Internal Support",
            ),
        ],
    )
    fill(
        IncWoAllResolvedCacheRepository(),
        "inc_wo_all_resolved",
        [
            dict(
                incident_numeric_id=1,
                incident_status="In Progress",
                wo_count=2,
                resolved_wo_count=2,
                all_wo_is_resolved=1,
            ),
            dict(
                incident_numeric_id=2,
                incident_status="Closed",
                wo_count=1,
                resolved_wo_count=1,
                all_wo_is_resolved=1,
            ),
        ],
    )


def test_every_badge_matches_full_row_reference(app):
    seed_mixed_counts()
    expected = reference_context()
    actual = services.live_badge_context()
    assert actual == expected
    assert actual["incident_counts"]["new"] == 1
    assert actual["incwo_counts"]["overdue_l3"] == 0
    assert actual["incwo_all_resolved_count"] == 1
    assert actual["ran_site_down_counts"]["Hub-Site"] == 1
    assert actual["ran_tech_down_counts"]["Gold"] == 1


def test_projection_is_request_local_and_has_no_stale_cross_request_ttl(app):
    repo = SiteCacheRepository()
    fill(
        repo,
        "site_cache",
        [dict(id=1, standard_code="1000", site_grade="Gold", name="unneeded wide field")],
    )
    counts = BadgeCacheRepository()
    first = counts.fetch_all("site_cache")
    assert set(first[0]) == {"standard_code", "hub_site", "site_grade"}
    assert counts.fetch_all("site_cache") is first
    fill(repo, "site_cache", [dict(id=2, standard_code="1001", site_grade="Silver")])
    assert BadgeCacheRepository().fetch_all("site_cache")[0]["standard_code"] == "1001"


def test_shared_technology_inventory_is_read_once(app):
    from app.database.cache import cache_conn_scope, close_request_cache_conn

    statements = []
    with app.test_request_context("/"):
        try:
            with cache_conn_scope() as conn:
                conn.set_trace_callback(statements.append)
            services.live_badge_context()
        finally:
            close_request_cache_conn()
    selected = [s for s in statements if "FROM site_technology_cache" in s]
    assert len(selected) == 1
    assert "ORDER BY" not in selected[0]


def test_mentor_filter_values_are_bound_not_interpolated(app):
    import pytest

    repo = BadgeCacheRepository()
    assert repo.fetch_where("ape_alarm", "site_code = ?", ("x' OR 1=1 --",)) == []
    with pytest.raises(ValueError):
        repo.fetch_all("ape_alarm; DROP TABLE site_cache")


def test_count_reads_share_snapshot_across_a_concurrent_commit(app):
    from app.database.cache import get_cache_conn, close_request_cache_conn
    from app.repositories.dashboard.badge_cache_repository import badge_read_snapshot

    seed_mixed_counts()
    with app.test_request_context("/dashboard/live-badges"):
        try:
            with badge_read_snapshot():
                counts = BadgeCacheRepository()
                counts.fetch_all("site_cache")
                writer = get_cache_conn()
                try:
                    writer.execute("UPDATE ape_alarm SET event_name='Changed after snapshot'")
                    writer.commit()
                finally:
                    writer.close()
                assert all(
                    row["event_name"] != "Changed after snapshot"
                    for row in counts.fetch_all("ape_alarm")
                )
            assert all(
                row["event_name"] == "Changed after snapshot"
                for row in BadgeCacheRepository().fetch_all("ape_alarm")
            )
        finally:
            close_request_cache_conn()


def test_alarm_count_projection_does_not_sort_or_select_wide_rows(app):
    from app.database.cache import cache_conn_scope, close_request_cache_conn

    statements = []
    with app.test_request_context("/dashboard/live-badges"):
        try:
            with cache_conn_scope() as conn:
                conn.set_trace_callback(statements.append)
            services.live_badge_context()
        finally:
            close_request_cache_conn()
    alarm_reads = [
        sql
        for sql in statements
        if any(
            "FROM " + table in sql
            for table in ("isp_pop_alarm_cache", "eze_alarm_cache", "tct_alarm_cache")
        )
    ]
    assert len(alarm_reads) == 3
    assert all("ORDER BY" not in sql and "SELECT *" not in sql for sql in alarm_reads)
    assert any(sql == "BEGIN" for sql in statements)
    assert any(sql == "ROLLBACK" for sql in statements)


def test_projected_columns_are_whitelisted(app):
    import pytest

    with pytest.raises(ValueError):
        BadgeCacheRepository().fetch_columns("tct_alarm_cache", ["alarm; DROP TABLE site_cache"])
